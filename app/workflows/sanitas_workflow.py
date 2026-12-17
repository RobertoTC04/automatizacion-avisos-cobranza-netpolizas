from app.core.logger import logger
from app.gmail.gmail_download import descargar_pdf
from app.gmail.gmail_service import GmailService
from app.gmail.pdf_content_validator import pdf_contiene_aviso
from app.models.sanitas import SanitasRecord
from app.models.workflow_result import WorkflowResult


class SanitasWorkflow:
    """
    Workflow inicial para Sanitas.

    Primera fase:
    - Recibe un SanitasRecord.
    - Busca el correo en Gmail usando registro.gmail_query (número limpio).
    - Obtiene el payload del correo.
    - Identifica el PDF Sanitas correcto.
    - Descarga el PDF en data/downloads/.

    No sube Excel ni toca NetPolizas. Eso se hará después en el batch.
    """

    # Prefijo del aviso en el nombre y el contenido del PDF. Los planes EPS
    # (Potestativo Familiar / Plan Regular) usan "EPS" en su propia subclase.
    prefijo_aviso = "PF-SCTR"

    def __init__(self, gmail_service: GmailService | None = None):
        self.gmail_service = gmail_service or GmailService()

    def run(self, registro: SanitasRecord) -> WorkflowResult:
        logger.info(
            "Iniciando workflow Sanitas para aviso: "
            f"{registro.aviso_original} | Gmail query: {registro.gmail_query}"
        )

        try:
            self.gmail_service.connect()

            mensajes = self.gmail_service.buscar_correos(registro.gmail_query)

            if not mensajes:
                return WorkflowResult(
                    success=False,
                    message="No se encontraron correos para el número limpio del aviso Sanitas.",
                    aviso=registro.aviso_limpio,
                )

            for mensaje_ref in mensajes:
                message_id = mensaje_ref["id"]
                mensaje = self.gmail_service.obtener_correo(message_id)

                candidatos = self.gmail_service.obtener_pdfs_candidatos(
                    mensaje=mensaje,
                    aviso_limpio=registro.aviso_limpio,
                    aviso_original=registro.aviso_original,
                    prefijo=self.prefijo_aviso,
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
                        prefijo=self.prefijo_aviso,
                    ):
                        logger.warning(
                            "PDF Sanitas descartado: no contiene el aviso exacto {} | {}",
                            registro.aviso_limpio,
                            filename,
                        )
                        try:
                            pdf_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                        continue

                    # Solo se marca como leído el correo que contiene el PDF validado.
                    self.gmail_service.marcar_como_leido(message_id)

                    logger.success(
                        "Workflow Sanitas completado con PDF validado por contenido: {}",
                        pdf_path,
                    )

                    return WorkflowResult(
                        success=True,
                        message="PDF Sanitas descargado y validado correctamente.",
                        aviso=registro.aviso_limpio,
                        pdf_path=pdf_path,
                    )

            return WorkflowResult(
                success=False,
                message="Se encontraron correos, pero ninguno tenía el PDF Sanitas correcto.",
                aviso=registro.aviso_limpio,
            )

        except Exception as error:
            logger.exception("Error ejecutando workflow Sanitas")

            return WorkflowResult(
                success=False,
                message="Error ejecutando workflow Sanitas.",
                aviso=registro.aviso_limpio,
                error=str(error),
            )
