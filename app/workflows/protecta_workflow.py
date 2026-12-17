from app.gmail.gmail_service import GmailService
from app.gmail.gmail_download import descargar_pdf
from app.gmail.pdf_content_validator import pdf_contiene_aviso
from app.models.protecta import ProtectaRecord
from app.models.workflow_result import WorkflowResult
from app.core.logger import logger


class ProtectaWorkflow:
    """
    Workflow inicial para Protecta.

    Primera fase:
    - Recibe un ProtectaRecord.
    - Busca el correo en Gmail usando aviso_original.
    - Obtiene el payload del correo.
    - Identifica el PDF correcto.
    - Descarga el PDF en data/downloads/.
    """

    def __init__(self, gmail_service: GmailService | None = None):
        self.gmail_service = gmail_service or GmailService()

    def run(self, registro: ProtectaRecord) -> WorkflowResult:
        logger.info(f"Iniciando workflow Protecta para aviso: {registro.aviso_original}")

        try:
            self.gmail_service.connect()

            mensajes = self.gmail_service.buscar_correos(registro.aviso_original)

            if not mensajes:
                return WorkflowResult(
                    success=False,
                    message="No se encontraron correos para el aviso.",
                    aviso=registro.aviso_limpio,
                )

            for mensaje_ref in mensajes:
                message_id = mensaje_ref["id"]

                mensaje = self.gmail_service.obtener_correo(message_id)

                candidatos = self.gmail_service.obtener_pdfs_candidatos(
                    mensaje=mensaje,
                    aviso_limpio=registro.aviso_limpio,
                    aviso_original=registro.aviso_original,
                    prefijo="AC-SCTR",
                )

                for candidato in candidatos:
                    attachment_id = candidato["attachment_id"]
                    filename = candidato["filename"]
                    local_filename = f"{registro.aviso_limpio}_{filename}"

                    pdf_path = descargar_pdf(
                        service=self.gmail_service.service,
                        message_id=message_id,
                        attachment_id=attachment_id,
                        filename=filename,
                        local_filename=local_filename,
                    )

                    if not pdf_contiene_aviso(
                        pdf_path,
                        aviso_limpio=registro.aviso_limpio,
                        prefijo="AC-SCTR",
                    ):
                        logger.warning(
                            "PDF Protecta descartado: no contiene el aviso exacto {} | {}",
                            registro.aviso_limpio,
                            filename,
                        )
                        try:
                            pdf_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                        continue

                    # Solo el mensaje que contiene el PDF correcto se marca como leído.
                    self.gmail_service.marcar_como_leido(message_id)

                    logger.success(
                        "Workflow Protecta completado con PDF validado por contenido: {}",
                        pdf_path,
                    )

                    return WorkflowResult(
                        success=True,
                        message="PDF Protecta descargado y validado correctamente.",
                        aviso=registro.aviso_limpio,
                        pdf_path=pdf_path,
                    )

            return WorkflowResult(
                success=False,
                message="Se encontraron correos, pero ninguno tenía el PDF correcto.",
                aviso=registro.aviso_limpio,
            )

        except Exception as error:
            logger.exception("Error ejecutando workflow Protecta")

            return WorkflowResult(
                success=False,
                message="Error ejecutando workflow Protecta.",
                aviso=registro.aviso_limpio,
                error=str(error),
            )