import re
from pathlib import Path

from app.automation.avisos import buscar_aviso_y_abrir_primas
from app.automation.browser import BrowserManager
from app.automation.clientes import buscar_cliente, abrir_polizas_del_cliente
from app.automation.crear_poliza import crear_poliza_pacifico
from app.automation.login import login
from app.automation.polizas_cliente import (
    abrir_formulario_anadir_poliza,
    buscar_poliza_cliente,
)
from app.automation.primas import buscar_aviso_en_primas_y_abrir_pdf
from app.automation.trama_primas import (
    abrir_trama_primas,
    subir_excel_trama_primas,
    trama_primas_procesada_correctamente,
)
from app.automation.upload_pdf import subir_pdf_aviso_si_no_existe
from app.config import NETPOLIZAS_URL
from app.core.logger import logger
from app.workflows.avisos_ya_registrados import omitir_avisos_ya_registrados
from app.excel.pacifico_excel_builder import generar_excel_pacifico
from app.models.pacifico import PacificoRecord
from app.models.pacifico_batch_result import PacificoBatchResult
from app.models.pacifico_pdf_data import PacificoPdfData
from app.models.pacifico_single_result import PacificoSingleResult
from app.workflows.pacifico_workflow import PacificoWorkflow


POLIZAS_URL = "https://netpolizas.com/admin/polizas"


class PacificoBatchWorkflow:
    """
    Workflow masivo Pacífico.

    Mantiene la misma lógica general que Protecta/Sanitas, pero con la fase
    Gmail especial de Pacífico: buscar correos candidatos, leer adjuntos PDF y
    seleccionar el PDF correcto por contenido del aviso.

    Importante:
    - La Trama Primas NO lleva compañía, ramo ni producto.
    - Compañía/ramo/producto solo se usan si el aviso no aparece y toca crear póliza.
    - Si no hay datos suficientes para crear póliza, el caso queda fallido con
      DATOS_POLIZA_INCOMPLETOS, no se crea a ciegas.
    """

    def __init__(
        self,
        permitir_crear_poliza: bool = True,
        subir_trama_inicial: bool = True,
        reintentar_trama: bool = True,
        queries_extra: list[str] | None = None,
    ):
        self.permitir_crear_poliza = permitir_crear_poliza
        self.subir_trama_inicial = subir_trama_inicial
        self.reintentar_trama = reintentar_trama
        self.pdf_workflow = PacificoWorkflow(queries_extra=queries_extra or [])

    def run(self, registros: list[PacificoRecord]) -> PacificoBatchResult:
        logger.info(f"Iniciando workflow masivo Pacífico. Registros: {len(registros)}")

        resultado_batch = PacificoBatchResult(
            total_detectados=len(registros),
        )

        # 0. Entrar a NetPolizas y omitir los avisos que ya están registrados,
        #    antes de buscarlos en Gmail o meterlos a la trama.
        browser = BrowserManager()
        try:
            page = browser.start()
            page.goto(NETPOLIZAS_URL)
            login(page)
            registros, ya_registrados = omitir_avisos_ya_registrados(
                page,
                registros,
                buscar_aviso=self._buscar_aviso,
                crear_resultado=self._crear_resultado,
                compania="Pacífico",
            )
            resultado_batch.exitosos.extend(ya_registrados)
        except Exception:
            browser.close()
            raise

        if not registros:
            logger.info("Todos los avisos Pacífico ya estaban registrados en NetPolizas.")
            browser.close()
            return resultado_batch

        registros_completos: list[PacificoRecord] = []
        pdf_data_por_aviso: dict[str, PacificoPdfData] = {}
        pdf_path_por_aviso: dict[str, Path] = {}

        # 1. Gmail + selección PDF + data fusionada TXT/PDF
        for index, registro in enumerate(registros, start=1):
            logger.info(
                f"[{index}/{len(registros)}] Descargando PDF Pacífico: "
                f"aviso={registro.aviso_limpio} | poliza={registro.poliza_certf}"
            )

            resultado_pdf = self.pdf_workflow.run(registro)

            if not resultado_pdf.success:
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_NO_ENCONTRADO_GMAIL",
                        message="No se pudo descargar PDF Pacífico desde Gmail.",
                        error=resultado_pdf.error or resultado_pdf.message,
                    )
                )
                continue

            pdf_path = resultado_pdf.pdf_path
            pdf_data = resultado_pdf.pdf_data
            # Marcado por el usuario como "No tiene PDF": se registra sin archivo.
            sin_pdf = bool(getattr(resultado_pdf, "sin_pdf", False))

            if not sin_pdf and (not pdf_path or not Path(pdf_path).exists()):
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_LOCAL_NO_EXISTE",
                        message="PDF Pacífico descargado no existe localmente.",
                    )
                )
                continue

            if not pdf_data:
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_DATA_NO_EXTRAIDA",
                        message="El PDF Pacífico se descargó, pero no devolvió datos extraídos.",
                        pdf_path=Path(pdf_path),
                    )
                )
                continue

            try:
                self._validar_pdf_vs_txt(registro, pdf_data)

                registros_completos.append(registro)
                pdf_data_por_aviso[registro.aviso_limpio] = pdf_data
                pdf_path_por_aviso[registro.aviso_limpio] = Path(pdf_path) if pdf_path else None

            except Exception as error:
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="ERROR_VALIDANDO_PDF",
                        message="No se pudo validar datos TXT/PDF Pacífico.",
                        poliza_certf=pdf_data.poliza_certf,
                        pdf_path=Path(pdf_path) if pdf_path else None,
                        compania=pdf_data.compania,
                        ramo=pdf_data.ramo,
                        producto=pdf_data.producto,
                        error=str(error),
                    )
                )

        resultado_batch.total_con_pdf = len(registros_completos)

        if not registros_completos:
            logger.warning("No hay registros Pacífico completos para procesar en NetPolizas.")
            browser.close()
            return resultado_batch

        # 2. Excel masivo universal
        try:
            excel_path = generar_excel_pacifico(
                registros=registros_completos,
                pdf_data_por_aviso=pdf_data_por_aviso,
            )
        except Exception:
            browser.close()
            raise

        logger.success(f"Excel masivo Pacífico generado: {excel_path}")

        try:
            # 3. Trama inicial. Para casos ya subidos se puede desactivar desde el test.
            if self.subir_trama_inicial:
                trama_ok = self._subir_trama(page, excel_path)

                if not trama_ok:
                    logger.warning(
                        "La primera carga masiva Pacífico no fue confirmada como correcta. "
                        "Se continuará validando aviso por aviso."
                    )
            else:
                logger.warning(
                    "SUBIR_TRAMA_INICIAL=False. Se omitirá la carga masiva y solo se validarán avisos existentes."
                )

            pendientes_reintento = []

            # 4. Procesar avisos después de Trama, o validar existentes si se omitió Trama.
            for index, registro in enumerate(registros_completos, start=1):
                logger.info(
                    f"[{index}/{len(registros_completos)}] Validando aviso Pacífico: "
                    f"{registro.aviso_limpio}"
                )

                pdf_data = pdf_data_por_aviso[registro.aviso_limpio]
                pdf_path = pdf_path_por_aviso[registro.aviso_limpio]

                aviso_existe = self._buscar_aviso(page, registro.aviso_limpio, pdf_data)

                if aviso_existe:
                    pdf_subido, pdf_duplicado = self._subir_pdf(
                        page=page,
                        aviso_limpio=registro.aviso_limpio,
                        pdf_path=pdf_path,
                    )

                    resultado_batch.exitosos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=True,
                            status="OK_AVISO_EXISTIA",
                            message=(
                                "Aviso Pacífico registrado sin PDF (no se subió documento)."
                                if pdf_path is None
                                else "Aviso Pacífico encontrado. PDF procesado."
                            ),
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=pdf_path,
                            excel_path=Path(excel_path),
                            cliente_existe=True,
                            poliza_existe=True,
                            pdf_subido=pdf_subido,
                            pdf_duplicado=pdf_duplicado,
                            compania=pdf_data.compania,
                            ramo=pdf_data.ramo,
                            producto=pdf_data.producto,
                        )
                    )
                    continue

                # 5. Aviso no existe: validar cliente y póliza.
                documento_busqueda = self._obtener_documento_cliente(registro, pdf_data)

                if not documento_busqueda:
                    resultado_batch.fallidos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=False,
                            status="DOCUMENTO_CLIENTE_NO_DETECTADO",
                            message=(
                                "El aviso no aparece y no se pudo determinar documento/nombre "
                                "para buscar cliente en NetPolizas."
                            ),
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=pdf_path,
                            excel_path=Path(excel_path),
                            compania=pdf_data.compania,
                            ramo=pdf_data.ramo,
                            producto=pdf_data.producto,
                        )
                    )
                    continue

                cliente_existe = buscar_cliente(page, documento_busqueda)

                if not cliente_existe:
                    resultado_batch.pendientes_cliente.append(
                        self._crear_resultado(
                            registro=registro,
                            success=False,
                            status="CLIENTE_NO_EXISTE",
                            message=(
                                "Cliente no existe en NetPolizas. "
                                "Solicitar creación a otra área."
                            ),
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=pdf_path,
                            excel_path=Path(excel_path),
                            cliente_existe=False,
                            documento=documento_busqueda,
                            compania=pdf_data.compania,
                            ramo=pdf_data.ramo,
                            producto=pdf_data.producto,
                        )
                    )
                    continue

                polizas_abiertas = abrir_polizas_del_cliente(page, documento_busqueda)

                if not polizas_abiertas:
                    resultado_batch.fallidos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=False,
                            status="NO_ABRIO_POLIZAS_CLIENTE",
                            message="Cliente existe, pero no se pudo abrir pólizas del cliente.",
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=pdf_path,
                            excel_path=Path(excel_path),
                            cliente_existe=True,
                            documento=documento_busqueda,
                            compania=pdf_data.compania,
                            ramo=pdf_data.ramo,
                            producto=pdf_data.producto,
                        )
                    )
                    continue

                poliza_existe = buscar_poliza_cliente(page, pdf_data.poliza_certf)
                poliza_creada = False

                if not poliza_existe:
                    if not self.permitir_crear_poliza:
                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="POLIZA_NO_EXISTE_CREACION_DESACTIVADA",
                                message="Póliza no existe y creación automática está desactivada.",
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=False,
                                documento=documento_busqueda,
                                compania=pdf_data.compania,
                                ramo=pdf_data.ramo,
                                producto=pdf_data.producto,
                            )
                        )
                        continue

                    if not self._datos_para_crear_poliza_completos(pdf_data):
                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="DATOS_POLIZA_INCOMPLETOS",
                                message=(
                                    "La póliza no existe, pero faltan compañía/ramo/producto/moneda "
                                    "para crearla automáticamente."
                                ),
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=False,
                                documento=documento_busqueda,
                                compania=pdf_data.compania,
                                ramo=pdf_data.ramo,
                                producto=pdf_data.producto,
                            )
                        )
                        continue

                    formulario_abierto = abrir_formulario_anadir_poliza(page)

                    if not formulario_abierto:
                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="NO_ABRIO_FORMULARIO_POLIZA",
                                message="No se pudo abrir formulario Añadir Póliza.",
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=False,
                                documento=documento_busqueda,
                                compania=pdf_data.compania,
                                ramo=pdf_data.ramo,
                                producto=pdf_data.producto,
                            )
                        )
                        continue

                    poliza_creada = crear_poliza_pacifico(
                        page=page,
                        registro=registro,
                        pdf_data=pdf_data,
                    )

                    if not poliza_creada:
                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="ERROR_CREANDO_POLIZA",
                                message="Se intentó crear la póliza Pacífico, pero no se confirmó guardado.",
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=False,
                                documento=documento_busqueda,
                                compania=pdf_data.compania,
                                ramo=pdf_data.ramo,
                                producto=pdf_data.producto,
                            )
                        )
                        continue

                pendientes_reintento.append(
                    {
                        "registro": registro,
                        "pdf_data": pdf_data,
                        "pdf_path": pdf_path,
                        "poliza_existe": poliza_existe,
                        "poliza_creada": poliza_creada,
                        "documento_busqueda": documento_busqueda,
                    }
                )

            # 6. Reintento de Trama si hubo pólizas validadas/creadas sin aviso.
            if pendientes_reintento:
                if not self.reintentar_trama:
                    for item in pendientes_reintento:
                        registro = item["registro"]
                        pdf_data = item["pdf_data"]
                        pdf_path = item["pdf_path"]

                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="REINTENTO_TRAMA_DESACTIVADO",
                                message=(
                                    "Póliza existe o fue creada, pero el reintento de Trama "
                                    "está desactivado."
                                ),
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=item["poliza_existe"],
                                poliza_creada=item["poliza_creada"],
                                documento=item["documento_busqueda"],
                                compania=pdf_data.compania,
                                ramo=pdf_data.ramo,
                                producto=pdf_data.producto,
                            )
                        )
                    return resultado_batch

                logger.info(
                    f"Reintentando Trama Pacífico para pendientes: {len(pendientes_reintento)}"
                )

                trama_ok_2 = self._subir_trama(page, excel_path)

                if not trama_ok_2:
                    for item in pendientes_reintento:
                        registro = item["registro"]
                        pdf_data = item["pdf_data"]
                        pdf_path = item["pdf_path"]

                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="TRAMA_FALLO_REINTENTO",
                                message="Falló la Trama después de validar o crear póliza Pacífico.",
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=item["poliza_existe"],
                                poliza_creada=item["poliza_creada"],
                                documento=item["documento_busqueda"],
                                compania=pdf_data.compania,
                                ramo=pdf_data.ramo,
                                producto=pdf_data.producto,
                            )
                        )

                    return resultado_batch

                for item in pendientes_reintento:
                    registro = item["registro"]
                    pdf_data = item["pdf_data"]
                    pdf_path = item["pdf_path"]

                    aviso_existe = self._buscar_aviso(page, registro.aviso_limpio, pdf_data)

                    if not aviso_existe:
                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="AVISO_NO_APARECE_DESPUES_REINTENTO",
                                message=(
                                    "La póliza existe o fue creada, se reintentó Trama, "
                                    "pero el aviso Pacífico aún no aparece."
                                ),
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=item["poliza_existe"],
                                poliza_creada=item["poliza_creada"],
                                documento=item["documento_busqueda"],
                                compania=pdf_data.compania,
                                ramo=pdf_data.ramo,
                                producto=pdf_data.producto,
                            )
                        )
                        continue

                    pdf_subido, pdf_duplicado = self._subir_pdf(
                        page=page,
                        aviso_limpio=registro.aviso_limpio,
                        pdf_path=pdf_path,
                    )

                    resultado_batch.exitosos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=True,
                            status="OK_POLIZA_VALIDADA_O_CREADA",
                            message="Aviso Pacífico procesado después de validar o crear póliza. "
                                + ("Sin PDF (no se subió documento)." if pdf_path is None else "PDF procesado."),
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=pdf_path,
                            excel_path=Path(excel_path),
                            cliente_existe=True,
                            poliza_existe=item["poliza_existe"],
                            poliza_creada=item["poliza_creada"],
                            pdf_subido=pdf_subido,
                            pdf_duplicado=pdf_duplicado,
                            documento=item["documento_busqueda"],
                            compania=pdf_data.compania,
                            ramo=pdf_data.ramo,
                            producto=pdf_data.producto,
                        )
                    )

            return resultado_batch

        finally:
            browser.close()

    def _validar_pdf_vs_txt(self, registro: PacificoRecord, pdf_data: PacificoPdfData) -> None:
        if not re.fullmatch(r"\d{5,20}", str(pdf_data.poliza_certf or "")):
            raise ValueError(
                f"La póliza extraída del PDF Pacífico no es numérica: {pdf_data.poliza_certf!r}. "
                "Se bloquea el registro antes de NetPolizas."
            )

        if pdf_data.aviso_limpio and pdf_data.aviso_limpio != registro.aviso_limpio:
            raise ValueError(
                "El aviso del PDF no coincide con el TXT: "
                f"PDF={pdf_data.aviso_limpio} | TXT={registro.aviso_limpio}"
            )

        # Pacífico puede mostrar en el TXT/OCR un código comercial/certificado
        # diferente al número real de Póliza/Contrato del PDF. El aviso exacto
        # identifica el documento y la póliza del PDF es la fuente oficial.
        if pdf_data.poliza_certf and pdf_data.poliza_certf != registro.poliza_certf:
            logger.warning(
                "Póliza Pacífico distinta entre TXT/OCR y PDF; se usará la del PDF. "
                f"PDF={pdf_data.poliza_certf} | TXT={registro.poliza_certf}"
            )


    def _subir_trama(self, page, excel_path: Path) -> bool:
        abrir_trama_primas(page)

        resultado = subir_excel_trama_primas(page, str(excel_path))

        logger.info(f"Resultado Trama Pacífico:\n{resultado}")

        return trama_primas_procesada_correctamente(resultado)

    def _buscar_aviso(self, page, aviso_limpio: str, pdf_data) -> bool:
        page.goto(POLIZAS_URL)
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        return buscar_aviso_y_abrir_primas(
            page,
            aviso_limpio,
            poliza=getattr(pdf_data, "poliza_certf", None),
            compania=getattr(pdf_data, "compania", None),
            ramo=getattr(pdf_data, "ramo", None),
            producto=getattr(pdf_data, "producto", None),
            vigencia_inicio=getattr(pdf_data, "vigencia_inicio", None),
            vigencia_fin=getattr(pdf_data, "vigencia_fin", None),
        )

    def _subir_pdf(self, page, aviso_limpio: str, pdf_path: Path | None) -> tuple[bool, bool]:
        if pdf_path is None:
            logger.info("Aviso Pacífico {} registrado sin PDF (marcado 'No tiene PDF').", aviso_limpio)
            return False, False

        buscar_aviso_en_primas_y_abrir_pdf(page, aviso_limpio)

        pdf_subido = subir_pdf_aviso_si_no_existe(page, str(pdf_path))

        if pdf_subido:
            return True, False

        return False, True

    def _obtener_documento_cliente(self, registro: PacificoRecord, pdf_data: PacificoPdfData) -> str | None:
        for valor in (
            pdf_data.ruc,
            registro.documento_legal,
            registro.cliente,
            pdf_data.cliente,
        ):
            if valor:
                return str(valor).strip()
        return None

    def _datos_para_crear_poliza_completos(self, pdf_data: PacificoPdfData) -> bool:
        if not (pdf_data.compania and pdf_data.moneda):
            return False
        # Ramo/producto desconocidos: se eligen en pantalla al crear la póliza.
        from app.application.confirmaciones import hay_pantalla

        return bool(pdf_data.ramo and pdf_data.producto) or hay_pantalla()

    def _crear_resultado(
        self,
        registro: PacificoRecord,
        success: bool,
        status: str,
        message: str,
        poliza_certf=None,
        pdf_path=None,
        excel_path=None,
        cliente_existe=None,
        poliza_existe=None,
        poliza_creada=False,
        pdf_subido=False,
        pdf_duplicado=False,
        documento=None,
        compania=None,
        ramo=None,
        producto=None,
        error=None,
    ) -> PacificoSingleResult:
        return PacificoSingleResult(
            success=success,
            status=status,
            message=message,
            aviso_original=registro.aviso_original,
            aviso_limpio=registro.aviso_limpio,
            cliente=registro.cliente,
            documento=documento or self._obtener_documento_cliente(
                registro,
                PacificoPdfData(
                    aviso_original=registro.aviso_original,
                    aviso_limpio=registro.aviso_limpio,
                    poliza_certf=registro.poliza_certf,
                    ruc=None,
                    cliente=registro.cliente,
                ),
            ),
            poliza_certf=poliza_certf,
            pdf_path=pdf_path,
            excel_path=excel_path,
            cliente_existe=cliente_existe,
            poliza_existe=poliza_existe,
            poliza_creada=poliza_creada,
            pdf_subido=pdf_subido,
            pdf_duplicado=pdf_duplicado,
            compania=compania or registro.compania,
            ramo=ramo or registro.ramo,
            producto=producto or registro.producto,
            error=error,
        )
