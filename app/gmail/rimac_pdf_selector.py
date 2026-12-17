import base64
import re
import unicodedata
from pathlib import Path

from app.core.logger import logger
from app.extractors.rimac_pdf_extractor import (
    extraer_datos_pdf_rimac,
    nombre_pdf_rimac,
    pdf_contiene_aviso_rimac,
)
from app.models.rimac import RimacRecord
from app.models.rimac_pdf_data import RimacPdfData


DOWNLOADS_DIR = Path("data/downloads")


def normalizar_texto(valor: str | None) -> str:
    if not valor:
        return ""
    valor = unicodedata.normalize("NFKD", str(valor))
    valor = "".join(c for c in valor if not unicodedata.combining(c))
    valor = re.sub(r"\s+", " ", valor)
    return valor.strip().upper()


def es_pdf_liquidacion_rimac(filename: str | None) -> bool:
    """
    Rímac: solo se consideran PDFs cuyo nombre contenga 'liquidacion' OJITO xd
    en cualquier variación de mayúsculas/minúsculas/tilde.
    """
    nombre = normalizar_texto(filename or "")
    return nombre.endswith(".PDF") and "LIQUIDACION" in nombre


def iterar_partes_gmail(partes):
    for parte in partes or []:
        yield parte
        subpartes = parte.get("parts", [])
        if subpartes:
            yield from iterar_partes_gmail(subpartes)


def obtener_adjuntos_pdf_liquidacion(mensaje) -> list[tuple[str, str]]:
    partes = mensaje.get("payload", {}).get("parts", [])
    adjuntos = []

    for parte in iterar_partes_gmail(partes):
        if parte.get("mimeType") != "application/pdf":
            continue
        attachment_id = parte.get("body", {}).get("attachmentId")
        filename = parte.get("filename") or "adjunto.pdf"
        if attachment_id and es_pdf_liquidacion_rimac(filename):
            adjuntos.append((attachment_id, filename))

    return adjuntos


def descargar_attachment_pdf_temporal(service, message_id: str, attachment_id: str, filename: str) -> Path:
    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

    attachment = (
        service.users()
        .messages()
        .attachments()
        .get(userId="me", messageId=message_id, id=attachment_id)
        .execute()
    )

    data = attachment["data"]
    pdf_bytes = base64.urlsafe_b64decode(data)

    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", filename or "adjunto.pdf")
    temp_path = DOWNLOADS_DIR / f"_tmp_rimac_{message_id}_{safe_name}"
    temp_path.write_bytes(pdf_bytes)

    return temp_path


def seleccionar_pdf_rimac_desde_mensaje(
    service,
    mensaje,
    registro: RimacRecord,
) -> tuple[Path, RimacPdfData] | None:
    """
    Revisa solo PDFs de Liquidación dentro de un mensaje Gmail.

    Si no hay PDF con nombre Liquidación, retorna None.
    Si hay varios, abre cada uno y selecciona el que contiene el aviso.
    """
    message_id = mensaje["id"]
    adjuntos = obtener_adjuntos_pdf_liquidacion(mensaje)

    if not adjuntos:
        logger.info(f"Mensaje Rímac sin PDF de Liquidación: {message_id}")
        return None

    for attachment_id, filename in adjuntos:
        temp_path = descargar_attachment_pdf_temporal(service, message_id, attachment_id, filename)

        try:
            if not pdf_contiene_aviso_rimac(
                temp_path,
                registro.aviso_limpio,
                aviso_original=registro.aviso_original,
            ):
                temp_path.unlink(missing_ok=True)
                continue

            pdf_data = extraer_datos_pdf_rimac(
                temp_path,
                aviso_limpio_hint=registro.aviso_limpio,
                aviso_original_hint=registro.aviso_original,
                poliza_hint=registro.poliza_certf,
                producto_txt_hint=registro.producto_txt,
            )

            final_name = nombre_pdf_rimac(pdf_data.poliza_certf, pdf_data.aviso_limpio)
            final_path = DOWNLOADS_DIR / final_name

            if final_path.exists():
                final_path.unlink()

            temp_path.replace(final_path)
            logger.success(f"PDF Rímac Liquidación seleccionado y renombrado: {final_path}")
            return final_path, pdf_data

        except Exception as error:
            logger.warning(f"No se pudo usar adjunto Rímac {filename}: {error}")
            temp_path.unlink(missing_ok=True)

    return None
