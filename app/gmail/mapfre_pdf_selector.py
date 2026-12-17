from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

from app.extractors.mapfre_pdf_extractor import (
    extraer_datos_pdf_mapfre,
    extraer_texto_pdf_mapfre,
    pdf_contiene_aviso_mapfre,
)
from app.models.mapfre import MapfreRecord
from app.models.mapfre_pdf_data import MapfrePdfData


DOWNLOADS_DIR = Path("data/downloads")


def _iter_parts(parts: list[dict[str, Any]] | None):
    for part in parts or []:
        yield part
        yield from _iter_parts(part.get("parts"))


def _iter_pdf_attachments(message: dict[str, Any]):
    payload = message.get("payload", {})
    for part in _iter_parts(payload.get("parts")):
        mime_type = str(part.get("mimeType", "")).lower()
        filename = part.get("filename") or "adjunto.pdf"
        attachment_id = part.get("body", {}).get("attachmentId")

        if (
            attachment_id
            and (
                mime_type == "application/pdf"
                or str(filename).lower().endswith(".pdf")
            )
        ):
            yield attachment_id, filename


def _download_attachment(
    service,
    *,
    message_id: str,
    attachment_id: str,
    filename: str,
) -> Path:
    attachment = (
        service.users()
        .messages()
        .attachments()
        .get(
            userId="me",
            messageId=message_id,
            id=attachment_id,
        )
        .execute()
    )
    data = base64.urlsafe_b64decode(attachment["data"])

    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", filename)
    target = DOWNLOADS_DIR / (
        f"_tmp_mapfre_{message_id}_{safe_name}"
    )
    target.write_bytes(data)
    return target


def seleccionar_pdf_mapfre_desde_mensaje(
    service,
    mensaje: dict[str, Any],
    registro: MapfreRecord,
) -> tuple[Path, MapfrePdfData] | None:

    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    message_id = mensaje["id"]

    for attachment_id, filename in _iter_pdf_attachments(mensaje):
        temp_path = _download_attachment(
            service,
            message_id=message_id,
            attachment_id=attachment_id,
            filename=filename,
        )

        try:
            text = extraer_texto_pdf_mapfre(temp_path)

            if not pdf_contiene_aviso_mapfre(
                temp_path,
                registro.aviso_limpio,
                texto=text,
            ):
                temp_path.unlink(missing_ok=True)
                continue

            pdf_data = extraer_datos_pdf_mapfre(
                temp_path,
                aviso_hint=registro.aviso_limpio,
                poliza_hint=registro.poliza_certf,
                compania_hint=registro.compania,
                nombre_ramo_hint=registro.nombre_ramo,
            )

            final_path = DOWNLOADS_DIR / pdf_data.pdf_filename
            final_path.unlink(missing_ok=True)
            temp_path.replace(final_path)
            return final_path, pdf_data

        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

    return None
