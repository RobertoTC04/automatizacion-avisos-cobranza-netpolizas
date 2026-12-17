from pathlib import Path

from app.automation.avisos import buscar_aviso_y_abrir_primas
from app.automation.browser import BrowserManager
from app.automation.clientes import buscar_cliente, abrir_polizas_del_cliente
from app.automation.crear_poliza import crear_poliza_sanitas_sctr_salud
from app.automation.importe_comision_aviso import revisar_importe_si_corresponde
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
from app.core.credit_note import aviso_netpolizas_nota_credito
from app.excel.sanitas_excel_builder import generar_excel_sanitas
from app.extractors.sanitas_pdf_extractor import extraer_datos_pdf_sanitas
from app.models.sanitas import SanitasRecord
from app.models.sanitas_batch_result import SanitasBatchResult
from app.models.sanitas_single_result import SanitasSingleResult
from app.workflows.sanitas_workflow import SanitasWorkflow


POLIZAS_URL = "https://netpolizas.com/admin/polizas"


def _con_nota(mensaje: str, nota: str | None) -> str:
    return f"{mensaje} {nota}" if nota else mensaje


class SanitasBatchWorkflow:
    """
    Workflow masivo Sanitas SCTR Salud.

    Mantiene la misma lógica funcional que ProtectaBatchWorkflow, pero con
    extractores/modelos/creación de póliza propios de Sanitas.

    Flujo:
    1. Descarga PDFs desde Gmail usando el número limpio del aviso.
    2. Extrae datos de cada PDF Sanitas.
    3. Genera un solo Excel masivo con la plantilla oficial de NetPolizas.
    4. Sube Trama Primas una vez.
    5. Recorre avisos:
       - si el aviso existe, sube PDF.
       - si no existe, valida cliente y póliza.
       - si falta cliente, lo deja como pendiente para otra área.
       - si falta póliza, la crea como SANITAS EPS / SCTR / SALUD.
    6. Si hubo pólizas validadas/creadas, reintenta Trama y sube PDFs.
    """

    # SCTR Salud: el PDF de una Nota de Crédito no se sube (regla de negocio).
    # Los planes EPS lo cambian en su subclase.
    sube_pdf_nota_credito = False

    # SCTR Salud: revisa el importe de comisión del aviso cuando la póliza ya
    # existía. Los planes EPS lo apagan en su subclase.
    revisa_importe_comision = True

    def __init__(self, permitir_crear_poliza: bool = True):
        self.permitir_crear_poliza = permitir_crear_poliza
        self.pdf_workflow = SanitasWorkflow()

    def run(self, registros: list[SanitasRecord]) -> SanitasBatchResult:
        logger.info(f"Iniciando workflow masivo Sanitas. Registros: {len(registros)}")

        resultado_batch = SanitasBatchResult(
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
                clave_busqueda=aviso_netpolizas_nota_credito,
                compania="Sanitas",
            )
            resultado_batch.exitosos.extend(ya_registrados)
        except Exception:
            browser.close()
            raise

        if not registros:
            logger.info("Todos los avisos Sanitas ya estaban registrados en NetPolizas.")
            browser.close()
            return resultado_batch

        completos_por_aviso: set[str] = set()
        pdf_data_por_aviso = {}
        pdf_path_por_aviso = {}

        # 1. Gmail + PDF data. Las Notas de Crédito emparejadas reutilizan
        #    los datos del PDF de su lado positivo y no vuelven a buscar Gmail.
        registros_gmail = [
            registro
            for registro in registros
            if not (registro.es_nota_credito and registro.aviso_relacionado)
        ]

        for index, registro in enumerate(registros_gmail, start=1):
            logger.info(
                f"[{index}/{len(registros_gmail)}] Descargando PDF Sanitas: "
                f"{registro.aviso_original} | Gmail query: {registro.gmail_query}"
            )

            resultado_pdf = self.pdf_workflow.run(registro)

            if not resultado_pdf.success:
                mensaje = (
                    "Nota de Crédito / devolución sin PDF asociado en Gmail. "
                    "Puede recuperarse manualmente validando por Documento Legal."
                    if registro.es_nota_credito
                    else "No se pudo descargar PDF Sanitas desde Gmail."
                )
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_NO_ENCONTRADO_GMAIL",
                        message=mensaje,
                        error=resultado_pdf.error or resultado_pdf.message,
                    )
                )
                continue

            pdf_path = resultado_pdf.pdf_path

            if not pdf_path or not Path(pdf_path).exists():
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_LOCAL_NO_EXISTE",
                        message="PDF Sanitas descargado no existe localmente.",
                    )
                )
                continue

            try:
                # Recuperación manual puede entregar el PDF ya extraído. Es
                # indispensable para una Nota de Crédito porque el PDF base puede
                # contener el aviso SCTR positivo y no el código FN/NC negativo.
                pdf_data = getattr(resultado_pdf, "pdf_data", None)
                if pdf_data is None:
                    pdf_data = self._extraer_datos_pdf(pdf_path, registro)

                pdf_path = Path(pdf_path)
                nombre_pdf = f"{pdf_data.poliza_certf}_{registro.aviso_limpio}.pdf"
                pdf_path_normalizado = pdf_path.with_name(nombre_pdf)
                if pdf_path != pdf_path_normalizado:
                    if pdf_path_normalizado.exists():
                        pdf_path_normalizado.unlink()
                    pdf_path.replace(pdf_path_normalizado)
                    pdf_path = pdf_path_normalizado
                    logger.info("PDF normalizado para carga: {}", pdf_path.name)

                if (
                    not registro.es_nota_credito
                    and pdf_data.aviso_limpio != registro.aviso_limpio
                ):
                    raise ValueError(
                        "El aviso del PDF no coincide con el TXT: "
                        f"PDF={pdf_data.aviso_limpio} | TXT={registro.aviso_limpio}"
                    )

                if pdf_data.ruc and pdf_data.ruc != registro.ruc:
                    raise ValueError(
                        "El documento/RUC del PDF no coincide con el TXT: "
                        f"PDF={pdf_data.ruc} | TXT={registro.ruc}"
                    )

                if pdf_data.prima_neta is not None:
                    prima_pdf = abs(float(pdf_data.prima_neta))
                    prima_txt = abs(float(registro.prima_neta))
                    if abs(prima_pdf - prima_txt) > 0.01:
                        raise ValueError(
                            "La prima neta del PDF no coincide con el TXT: "
                            f"PDF={pdf_data.prima_neta} | TXT={registro.prima_neta}"
                        )

                completos_por_aviso.add(registro.aviso_limpio)
                pdf_data_por_aviso[registro.aviso_limpio] = pdf_data
                pdf_path_por_aviso[registro.aviso_limpio] = pdf_path

            except Exception as error:
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="ERROR_EXTRAYENDO_PDF",
                        message="No se pudo extraer o validar datos del PDF Sanitas.",
                        pdf_path=Path(pdf_path),
                        error=str(error),
                    )
                )

        # 1.b. Una Nota de Crédito emparejada con el registro SCTR positivo
        # reutiliza exactamente los datos oficiales ya extraídos de ese PDF.
        for registro in registros:
            if not (registro.es_nota_credito and registro.aviso_relacionado):
                continue

            aviso_base = registro.aviso_relacionado
            if aviso_base not in pdf_data_por_aviso:
                resultado_batch.fallidos.append(
                    self._crear_resultado(
                        registro=registro,
                        success=False,
                        status="PDF_BASE_NOTA_CREDITO_NO_DISPONIBLE",
                        message=(
                            "Nota de Crédito / devolución detectada, pero no se pudo "
                            "obtener el PDF de su registro SCTR positivo. Puede recuperarse "
                            "manualmente por Documento Legal."
                        ),
                    )
                )
                continue

            completos_por_aviso.add(registro.aviso_limpio)
            pdf_data_por_aviso[registro.aviso_limpio] = pdf_data_por_aviso[aviso_base]
            # Solo se conserva como fuente interna; jamás se sube para la devolución.
            pdf_path_por_aviso[registro.aviso_limpio] = pdf_path_por_aviso[aviso_base]
            logger.info(
                "Nota de Crédito {} relacionada con aviso positivo {}; "
                "se reutilizan datos PDF sin programar carga de archivo.",
                registro.aviso_original,
                aviso_base,
            )

        registros_completos = [
            registro for registro in registros if registro.aviso_limpio in completos_por_aviso
        ]

        resultado_batch.total_con_pdf = len(registros_completos)

        if not registros_completos:
            logger.warning("No hay registros Sanitas completos para subir a NetPolizas.")
            browser.close()
            return resultado_batch

        # 2. Excel masivo
        try:
            excel_path = generar_excel_sanitas(
                registros=registros_completos,
                pdf_data_por_aviso=pdf_data_por_aviso,
            )
        except Exception:
            browser.close()
            raise

        logger.success(f"Excel masivo Sanitas generado: {excel_path}")

        try:

            # 3. Primer intento de Trama masiva
            trama_ok = self._subir_trama(page, excel_path)

            if not trama_ok:
                logger.warning(
                    "La primera carga masiva Sanitas no fue confirmada como correcta. "
                    "Se continuará validando aviso por aviso."
                )

            pendientes_reintento = []

            # 4. Procesar avisos después de primera Trama
            for index, registro in enumerate(registros_completos, start=1):
                logger.info(
                    f"[{index}/{len(registros_completos)}] Validando aviso Sanitas: "
                    f"{registro.aviso_original}"
                )

                pdf_data = pdf_data_por_aviso[registro.aviso_limpio]
                pdf_path = pdf_path_por_aviso[registro.aviso_limpio]

                # Si la primera Trama confirmó éxito, una Nota de Crédito ya
                # quedó registrada. No se vuelve a abrir Primas ni se intenta
                # subir PDF, porque para devoluciones esa carga está prohibida.
                if trama_ok and registro.es_nota_credito and not self.sube_pdf_nota_credito:
                    # La Trama la registró: la póliza ya existía.
                    nota_importe = revisar_importe_si_corresponde(self, page, registro, pdf_data)
                    resultado_batch.exitosos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=True,
                            status="OK_NOTA_CREDITO_TRAMA",
                            message=_con_nota(
                                "Nota de Crédito / devolución registrada por Carga Masiva. PDF no subido por regla de negocio.",
                                nota_importe,
                            ),
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=pdf_path,
                            excel_path=Path(excel_path),
                            pdf_subido=False,
                            pdf_duplicado=False,
                        )
                    )
                    continue

                aviso_busqueda = aviso_netpolizas_nota_credito(registro)
                aviso_existe = self._buscar_aviso(page, aviso_busqueda, pdf_data)

                if aviso_existe:
                    pdf_subido, pdf_duplicado = self._subir_pdf_si_corresponde(
                        page=page, registro=registro, pdf_path=pdf_path
                    )
                    # El aviso salió con la primera Trama: la póliza ya existía.
                    nota_importe = revisar_importe_si_corresponde(self, page, registro, pdf_data)

                    resultado_batch.exitosos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=True,
                            status="OK_AVISO_EXISTIA",
                            message=_con_nota(
                                "Nota de Crédito / devolución registrada. PDF no subido por regla de negocio."
                                if registro.es_nota_credito and not self.sube_pdf_nota_credito
                                else "Aviso Sanitas encontrado después de Trama. PDF procesado.",
                                nota_importe,
                            ),
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=pdf_path,
                            excel_path=Path(excel_path),
                            cliente_existe=True,
                            poliza_existe=True,
                            pdf_subido=pdf_subido,
                            pdf_duplicado=pdf_duplicado,
                        )
                    )
                    continue

                # 5. Aviso no existe: validar cliente y póliza
                cliente_existe = buscar_cliente(page, registro.ruc)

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
                        )
                    )
                    continue

                polizas_abiertas = abrir_polizas_del_cliente(page, registro.ruc)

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
                            )
                        )
                        continue

                    poliza_creada = self._crear_poliza(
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
                                message="Se intentó crear la póliza Sanitas, pero no se confirmó guardado.",
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=False,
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
                    }
                )

            # 6. Reintento masivo si hubo pólizas validadas/creadas sin aviso
            if pendientes_reintento:
                logger.info(
                    f"Reintentando Trama Sanitas para pendientes: {len(pendientes_reintento)}"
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
                                message="Falló la Trama después de validar o crear póliza Sanitas.",
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=item["poliza_existe"],
                                poliza_creada=item["poliza_creada"],
                            )
                        )

                    return resultado_batch

                # 7. Buscar aviso y subir PDF para pendientes
                for item in pendientes_reintento:
                    registro = item["registro"]
                    pdf_data = item["pdf_data"]
                    pdf_path = item["pdf_path"]

                    # El segundo intento de Trama ya confirmó la devolución.
                    # No corresponde buscar Primas ni cargar PDF para una NC.
                    if registro.es_nota_credito and not self.sube_pdf_nota_credito:
                        nota_importe = (
                            revisar_importe_si_corresponde(self, page, registro, pdf_data)
                            if item["poliza_existe"] and not item["poliza_creada"]
                            else None
                        )
                        resultado_batch.exitosos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=True,
                                status="OK_NOTA_CREDITO_TRAMA_REINTENTO",
                                message=_con_nota(
                                    "Nota de Crédito / devolución registrada después de validar o crear póliza. PDF no subido por regla de negocio.",
                                    nota_importe,
                                ),
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=item["poliza_existe"],
                                poliza_creada=item["poliza_creada"],
                                pdf_subido=False,
                                pdf_duplicado=False,
                            )
                        )
                        continue

                    aviso_busqueda = aviso_netpolizas_nota_credito(registro)
                    aviso_existe = self._buscar_aviso(page, aviso_busqueda, pdf_data)

                    if not aviso_existe:
                        resultado_batch.fallidos.append(
                            self._crear_resultado(
                                registro=registro,
                                success=False,
                                status="AVISO_NO_APARECE_DESPUES_REINTENTO",
                                message=(
                                    "La póliza existe o fue creada, se reintentó Trama, "
                                    "pero el aviso Sanitas aún no aparece."
                                ),
                                poliza_certf=pdf_data.poliza_certf,
                                pdf_path=pdf_path,
                                excel_path=Path(excel_path),
                                cliente_existe=True,
                                poliza_existe=item["poliza_existe"],
                                poliza_creada=item["poliza_creada"],
                            )
                        )
                        continue

                    pdf_subido, pdf_duplicado = self._subir_pdf_si_corresponde(
                        page=page, registro=registro, pdf_path=pdf_path
                    )
                    # Solo si la póliza ya existía; una póliza recién creada
                    # ya lleva el % de la liquidación.
                    nota_importe = (
                        revisar_importe_si_corresponde(self, page, registro, pdf_data)
                        if item["poliza_existe"] and not item["poliza_creada"]
                        else None
                    )

                    resultado_batch.exitosos.append(
                        self._crear_resultado(
                            registro=registro,
                            success=True,
                            status="OK_POLIZA_VALIDADA_O_CREADA",
                            message=_con_nota(
                                "Nota de Crédito / devolución registrada después de validar o crear póliza. "
                                "PDF no subido por regla de negocio."
                                if registro.es_nota_credito and not self.sube_pdf_nota_credito
                                else "Aviso Sanitas procesado después de validar o crear póliza. PDF procesado.",
                                nota_importe,
                            ),
                            poliza_certf=pdf_data.poliza_certf,
                            pdf_path=pdf_path,
                            excel_path=Path(excel_path),
                            cliente_existe=True,
                            poliza_existe=item["poliza_existe"],
                            poliza_creada=item["poliza_creada"],
                            pdf_subido=pdf_subido,
                            pdf_duplicado=pdf_duplicado,
                        )
                    )

            return resultado_batch

        finally:
            browser.close()

    def _extraer_datos_pdf(self, pdf_path, registro):
        """Lectura del PDF SCTR Salud. Los planes EPS la reemplazan en su subclase."""
        return extraer_datos_pdf_sanitas(pdf_path, aviso_hint=registro.aviso_original)

    def _crear_poliza(self, page, registro, pdf_data) -> bool:
        """Creación de póliza SCTR Salud. Los planes EPS la reemplazan en su subclase."""
        return crear_poliza_sanitas_sctr_salud(page=page, registro=registro, pdf_data=pdf_data)

    def _subir_trama(self, page, excel_path: Path) -> bool:
        abrir_trama_primas(page)

        resultado = subir_excel_trama_primas(page, str(excel_path))

        logger.info(f"Resultado Trama Sanitas:\n{resultado}")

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

    def _subir_pdf_si_corresponde(
        self, page, registro, pdf_path: Path
    ) -> tuple[bool, bool]:
        if getattr(registro, "es_nota_credito", False) and not self.sube_pdf_nota_credito:
            logger.info(
                "Nota de Crédito / devolución {}: se omite carga de PDF por regla de negocio.",
                registro.aviso_original,
            )
            return False, False
        return self._subir_pdf(page, aviso_netpolizas_nota_credito(registro), pdf_path)

    def _subir_pdf(self, page, aviso_limpio: str, pdf_path: Path) -> tuple[bool, bool]:
        buscar_aviso_en_primas_y_abrir_pdf(page, aviso_limpio)

        pdf_subido = subir_pdf_aviso_si_no_existe(page, str(pdf_path))

        if pdf_subido:
            return True, False

        return False, True

    def _crear_resultado(
        self,
        registro: SanitasRecord,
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
        error=None,
    ) -> SanitasSingleResult:
        return SanitasSingleResult(
            success=success,
            status=status,
            message=message,
            aviso_original=registro.aviso_original,
            aviso_limpio=registro.aviso_limpio,
            cliente=registro.cliente,
            documento=registro.ruc,
            documento_legal=getattr(registro, "documento_legal", None),
            es_nota_credito=bool(getattr(registro, "es_nota_credito", False)),
            poliza_certf=poliza_certf,
            pdf_path=pdf_path,
            excel_path=excel_path,
            cliente_existe=cliente_existe,
            poliza_existe=poliza_existe,
            poliza_creada=poliza_creada,
            pdf_subido=pdf_subido,
            pdf_duplicado=pdf_duplicado,
            error=error,
        )
