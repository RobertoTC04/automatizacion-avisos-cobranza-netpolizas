from pathlib import Path

from app.automation.avisos import buscar_aviso_y_abrir_primas
from app.automation.browser import BrowserManager
from app.automation.clientes import abrir_polizas_del_cliente, buscar_cliente
from app.automation.crear_poliza import crear_poliza_rimac
from app.automation.login import login
from app.automation.polizas_cliente import abrir_formulario_anadir_poliza, buscar_poliza_cliente
from app.automation.primas import buscar_aviso_en_primas_y_abrir_pdf
from app.automation.trama_primas import abrir_trama_primas, subir_excel_trama_primas, trama_primas_procesada_correctamente
from app.automation.upload_pdf import subir_pdf_aviso_si_no_existe
from app.config import NETPOLIZAS_URL
from app.core.logger import logger
from app.workflows.avisos_ya_registrados import omitir_avisos_ya_registrados
from app.excel.rimac_excel_builder import generar_excel_rimac
from app.models.rimac import RimacRecord
from app.models.rimac_batch_result import RimacBatchResult
from app.models.rimac_pdf_data import RimacPdfData
from app.models.rimac_single_result import RimacSingleResult
from app.workflows.rimac_workflow import RimacWorkflow


POLIZAS_URL = "https://netpolizas.com/admin/polizas"


class RimacBatchWorkflow:
    """
    Workflow masivo Rímac.

    Reglas clave:
    - Gmail se busca solo por aviso limpio.
    - Dentro de los correos encontrados solo se revisan PDFs con nombre Liquidacion/Liquidación.
    - La Trama Primas NO lleva compañía, ramo ni producto.
    - Compañía/ramo/producto solo se usan si el aviso no aparece y toca crear póliza.
    - Si faltan datos para crear póliza, el caso queda fallido con DATOS_POLIZA_INCOMPLETOS.
    """

    def __init__(
        self,
        permitir_crear_poliza: bool = True,
        subir_trama_inicial: bool = True,
        reintentar_trama: bool = True,
    ):
        self.permitir_crear_poliza = permitir_crear_poliza
        self.subir_trama_inicial = subir_trama_inicial
        self.reintentar_trama = reintentar_trama
        self.pdf_workflow = RimacWorkflow()

    def run(self, registros: list[RimacRecord]) -> RimacBatchResult:
        logger.info(f"Iniciando workflow masivo Rímac. Registros: {len(registros)}")

        resultado_batch = RimacBatchResult(total_detectados=len(registros))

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
                compania="Rímac",
            )
            resultado_batch.exitosos.extend(ya_registrados)
        except Exception:
            browser.close()
            raise

        if not registros:
            logger.info("Todos los avisos Rímac ya estaban registrados en NetPolizas.")
            browser.close()
            return resultado_batch
        registros_completos: list[RimacRecord] = []
        pdf_data_por_aviso: dict[str, RimacPdfData] = {}
        pdf_path_por_aviso: dict[str, Path] = {}

        # 1. Gmail + PDF Liquidación + datos fusionados TXT/PDF.
        for index, registro in enumerate(registros, start=1):
            logger.info(
                f"[{index}/{len(registros)}] Descargando PDF Rímac: "
                f"aviso={registro.aviso_limpio} | poliza={registro.poliza_certf}"
            )

            resultado_pdf = self.pdf_workflow.run(registro)

            if not resultado_pdf.success:
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_NO_ENCONTRADO_GMAIL",
                        message="No se pudo descargar PDF Liquidación Rímac desde Gmail.",
                        error=resultado_pdf.error or resultado_pdf.message,
                    )
                )
                continue

            pdf_path = resultado_pdf.pdf_path
            pdf_data = resultado_pdf.pdf_data

            if not pdf_path or not Path(pdf_path).exists():
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_LOCAL_NO_EXISTE",
                        message="PDF Rímac descargado no existe localmente.",
                    )
                )
                continue

            if not pdf_data:
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_DATA_NO_EXTRAIDA",
                        message="El PDF Rímac se descargó, pero no devolvió datos extraídos.",
                        pdf_path=Path(pdf_path),
                    )
                )
                continue

            try:
                self._validar_pdf_vs_txt(registro, pdf_data)
                faltantes_excel = self._faltantes_para_excel(registro, pdf_data)
                if faltantes_excel:
                    resultado_batch.fallidos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=False,
                            status="DATOS_EXCEL_INCOMPLETOS",
                            message=(
                                "El PDF Rímac se descargó, pero faltan datos obligatorios "
                                "para generar Trama Primas."
                            ),
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=Path(pdf_path),
                            compania=pdf_data.compania,
                            ramo=pdf_data.ramo,
                            producto=pdf_data.producto,
                            error="Faltan: " + ", ".join(faltantes_excel),
                        )
                    )
                    logger.warning(
                        f"Rímac omitido del Excel por datos incompletos: "
                        f"aviso={registro.aviso_limpio} | faltan={', '.join(faltantes_excel)}"
                    )
                    continue

                registros_completos.append(registro)
                pdf_data_por_aviso[registro.aviso_limpio] = pdf_data
                pdf_path_por_aviso[registro.aviso_limpio] = Path(pdf_path)
            except Exception as error:
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="ERROR_VALIDANDO_PDF",
                        message="No se pudo validar datos TXT/PDF Rímac.",
                        poliza_certf=pdf_data.poliza_certf,
                        pdf_path=Path(pdf_path),
                        compania=pdf_data.compania,
                        ramo=pdf_data.ramo,
                        producto=pdf_data.producto,
                        error=str(error),
                    )
                )

        resultado_batch.total_con_pdf = len(registros_completos)

        if not registros_completos:
            logger.warning("No hay registros Rímac completos para procesar en NetPolizas.")
            browser.close()
            return resultado_batch

        # 2. Excel masivo universal. Validará fechas/prima antes de generar.
        try:
            excel_path = generar_excel_rimac(
                registros=registros_completos,
                pdf_data_por_aviso=pdf_data_por_aviso,
            )
        except Exception:
            browser.close()
            raise

        logger.success(f"Excel masivo Rímac generado: {excel_path}")

        try:

            if self.subir_trama_inicial:
                trama_ok = self._subir_trama(page, excel_path)
                if not trama_ok:
                    logger.warning(
                        "La primera carga masiva Rímac no fue confirmada como correcta. "
                        "Se continuará validando aviso por aviso."
                    )
            else:
                logger.warning(
                    "SUBIR_TRAMA_INICIAL=False. Se omitirá la carga masiva y solo se validarán avisos existentes."
                )

            pendientes_reintento = []

            # 3. Aviso por aviso: subir PDF si existe; si no, cliente/póliza/creación.
            for index, registro in enumerate(registros_completos, start=1):
                logger.info(f"[{index}/{len(registros_completos)}] Validando aviso Rímac: {registro.aviso_limpio}")

                pdf_data = pdf_data_por_aviso[registro.aviso_limpio]
                pdf_path = pdf_path_por_aviso[registro.aviso_limpio]

                aviso_existe = self._buscar_aviso(page, registro.aviso_limpio, pdf_data)

                if aviso_existe:
                    pdf_subido, pdf_duplicado = self._subir_pdf(page, registro.aviso_limpio, pdf_path)
                    resultado_batch.exitosos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=True,
                            status="OK_AVISO_EXISTIA",
                            message="Aviso Rímac encontrado. PDF procesado.",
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

                documento_busqueda = self._obtener_documento_cliente(registro, pdf_data)

                if not documento_busqueda:
                    resultado_batch.fallidos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=False,
                            status="DOCUMENTO_CLIENTE_NO_DETECTADO",
                            message="El aviso no aparece y no se pudo determinar RUC/nombre para buscar cliente.",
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
                            message="Cliente no existe en NetPolizas. Solicitar creación a otra área.",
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
                                message="La póliza no existe, pero faltan compañía/ramo/producto para crearla automáticamente.",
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

                    poliza_creada = crear_poliza_rimac(page=page, registro=registro, pdf_data=pdf_data)
                    if not poliza_creada:
                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="ERROR_CREANDO_POLIZA",
                                message="Se intentó crear la póliza Rímac, pero no se confirmó guardado.",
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
                                message="Póliza existe o fue creada, pero el reintento de Trama está desactivado.",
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

                logger.info(f"Reintentando Trama Rímac para pendientes: {len(pendientes_reintento)}")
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
                                message="Falló la Trama después de validar o crear póliza Rímac.",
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
                                message="La póliza existe o fue creada, se reintentó Trama, pero el aviso Rímac aún no aparece.",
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

                    pdf_subido, pdf_duplicado = self._subir_pdf(page, registro.aviso_limpio, pdf_path)
                    resultado_batch.exitosos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=True,
                            status="OK_POLIZA_VALIDADA_O_CREADA",
                            message="Aviso Rímac procesado después de validar o crear póliza. PDF procesado.",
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

    def _validar_pdf_vs_txt(self, registro: RimacRecord, pdf_data: RimacPdfData) -> None:
        if pdf_data.aviso_limpio and pdf_data.aviso_limpio != registro.aviso_limpio:
            raise ValueError(f"El aviso del PDF no coincide con el TXT: PDF={pdf_data.aviso_limpio} | TXT={registro.aviso_limpio}")

        if pdf_data.poliza_certf and pdf_data.poliza_certf != registro.poliza_certf:
            raise ValueError(f"La póliza del PDF no coincide con el TXT: PDF={pdf_data.poliza_certf} | TXT={registro.poliza_certf}")

        if pdf_data.prima_neta is not None and abs(pdf_data.prima_neta - registro.prima_neta) > 0.01:
            raise ValueError(f"La prima neta del PDF/TXT fusionado no coincide con el TXT: PDF={pdf_data.prima_neta} | TXT={registro.prima_neta}")

    def _faltantes_para_excel(self, registro: RimacRecord, pdf_data: RimacPdfData) -> list[str]:
        faltantes: list[str] = []

        if not pdf_data.poliza_certf:
            faltantes.append("poliza_certf")
        if not pdf_data.aviso_limpio:
            faltantes.append("aviso_limpio")
        if not pdf_data.fecha_emision:
            faltantes.append("fecha_emision")
        if not pdf_data.vigencia_inicio:
            faltantes.append("vigencia_inicio")
        if not pdf_data.vigencia_fin:
            faltantes.append("vigencia_fin")
        if pdf_data.prima_neta is None:
            faltantes.append("prima_neta")
        if not registro.fecha_pago:
            faltantes.append("fecha_pago_txt")

        return faltantes

    def _subir_trama(self, page, excel_path: Path) -> bool:
        abrir_trama_primas(page)
        resultado = subir_excel_trama_primas(page, str(excel_path))
        logger.info(f"Resultado Trama Rímac:\n{resultado}")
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

    def _subir_pdf(self, page, aviso_limpio: str, pdf_path: Path) -> tuple[bool, bool]:
        buscar_aviso_en_primas_y_abrir_pdf(page, aviso_limpio)
        pdf_subido = subir_pdf_aviso_si_no_existe(page, str(pdf_path))
        if pdf_subido:
            return True, False
        return False, True

    def _obtener_documento_cliente(self, registro: RimacRecord, pdf_data: RimacPdfData) -> str | None:
        for valor in (pdf_data.ruc, pdf_data.cliente, registro.cliente):
            if valor:
                return str(valor).strip()
        return None

    def _datos_para_crear_poliza_completos(self, pdf_data: RimacPdfData) -> bool:
        return bool(pdf_data.compania and pdf_data.ramo and pdf_data.producto and pdf_data.moneda)

    def _crear_resultado(
        self,
        registro: RimacRecord,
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
    ) -> RimacSingleResult:
        return RimacSingleResult(
            success=success,
            status=status,
            message=message,
            aviso_original=registro.aviso_original,
            aviso_limpio=registro.aviso_limpio,
            cliente=registro.cliente,
            documento=documento or self._obtener_documento_cliente(
                registro,
                RimacPdfData(
                    aviso_original=registro.aviso_original,
                    aviso_limpio=registro.aviso_limpio,
                    poliza_certf=registro.poliza_certf,
                    fecha_emision=None,
                    vigencia_inicio=None,
                    vigencia_fin=None,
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
