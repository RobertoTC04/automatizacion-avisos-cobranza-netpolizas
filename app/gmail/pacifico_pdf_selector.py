import base64
import re
from pathlib import Path

from app.core.logger import logger
from app.extractors.pacifico_pdf_extractor import (
    aviso_en_texto_pacifico,
    extraer_datos_pdf_pacifico,
    extraer_texto_pdf,
    nombre_pdf_pacifico,
    validar_pdf_pacifico_para_trama,
)
from app.models.pacifico import PacificoRecord
from app.models.pacifico_pdf_data import PacificoPdfData


DOWNLOADS_DIR = Path("data/downloads")


def iterar_partes_gmail(partes):
    for parte in partes or []:
        yield parte
        subpartes = parte.get("parts", [])
        if subpartes:
            yield from iterar_partes_gmail(subpartes)


def obtener_adjuntos_pdf(mensaje) -> list[tuple[str, str]]:
    """
    Retorna attachment_id y filename de todos los PDFs, incluso si vienen anidados.
    """
    partes = mensaje.get("payload", {}).get("parts", [])
    adjuntos = []

    for parte in iterar_partes_gmail(partes):
        if parte.get("mimeType") != "application/pdf":
            continue
        attachment_id = parte.get("body", {}).get("attachmentId")
        filename = parte.get("filename") or "adjunto.pdf"
        if attachment_id:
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
    temp_path = DOWNLOADS_DIR / f"_tmp_pacifico_{message_id}_{safe_name}"
    temp_path.write_bytes(pdf_bytes)

    return temp_path


def seleccionar_pdf_pacifico_desde_mensaje(
    service,
    mensaje,
    registro: PacificoRecord,
) -> tuple[Path, PacificoPdfData] | None:
    message_id = mensaje["id"]
    adjuntos = obtener_adjuntos_pdf(mensaje)

    for attachment_id, filename in adjuntos:
        temp_path = descargar_attachment_pdf_temporal(service, message_id, attachment_id, filename)

        try:
            texto_pdf = extraer_texto_pdf(temp_path)

            if not aviso_en_texto_pacifico(texto_pdf, registro.aviso_limpio):
                temp_path.unlink(missing_ok=True)
                continue

            pdf_data = extraer_datos_pdf_pacifico(
                temp_path,
                aviso_limpio_hint=registro.aviso_limpio,
                poliza_hint=registro.poliza_certf,
                compania_hint=registro.compania,
                prod_hint=registro.prod,
                ram_hint=registro.ram,
                concepto_hint=registro.concepto,
            )

            valido, motivos = validar_pdf_pacifico_para_trama(
                texto=texto_pdf,
                pdf_data=pdf_data,
                aviso_limpio_hint=registro.aviso_limpio,
                poliza_hint=registro.poliza_certf,
            )

            if not valido:
                logger.warning(
                    "PDF Pacífico descartado porque no parece ser la liquidación correcta: "
                    f"{filename} | motivos={', '.join(motivos)}"
                )
                temp_path.unlink(missing_ok=True)
                continue

            final_name = nombre_pdf_pacifico(pdf_data.poliza_certf, pdf_data.aviso_limpio)
            final_path = DOWNLOADS_DIR / final_name

            if final_path.exists():
                final_path.unlink()

            temp_path.replace(final_path)
            logger.success(f"PDF Pacífico seleccionado y renombrado: {final_path}")
            return final_path, pdf_data

        except Exception as error:
            logger.warning(f"No se pudo usar adjunto Pacífico {filename}: {error}")
            temp_path.unlink(missing_ok=True)

    return None
