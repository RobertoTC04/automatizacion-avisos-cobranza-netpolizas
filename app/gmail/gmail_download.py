from pathlib import Path
import base64

from app.core.logger import logger


def descargar_pdf(service, message_id, attachment_id, filename, local_filename=None):

    logger.info(f"Descargando: {filename}")

    attachment = (
        service.users()
        .messages()
        .attachments()
        .get(
            userId="me",
            messageId=message_id,
            id=attachment_id
        )
        .execute()
    )

    data = attachment["data"]

    pdf = base64.urlsafe_b64decode(data)

    carpeta = Path("data/downloads")
    carpeta.mkdir(parents=True, exist_ok=True)

    nombre_local = Path(local_filename or filename).name
    ruta = carpeta / nombre_local

    with open(ruta, "wb") as f:
        f.write(pdf)

    logger.success(f"PDF descargado: {ruta}")

    return ruta