from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.extractors.la_positiva_pdf_extractor import extraer_datos_pdf_la_positiva
from app.gmail.gmail_service import GmailService
from app.gmail.gmail_download import descargar_pdf
from app.models.la_positiva import LaPositivaRecord
from app.models.la_positiva_pdf_data import LaPositivaPdfData


DOWNLOAD_DIR = Path("data/downloads")


@dataclass
class LaPositivaWorkflowResult:
    success: bool
    status: str
    message: str
    aviso_original: str
    aviso_limpio: str
    poliza_certf: str | None = None
    cliente: str | None = None
    documento: str | None = None
    pdf_path: Path | None = None
    pdf_data: LaPositivaPdfData | None = None
    error: str | None = None


class LaPositivaWorkflow:
    """Busca exclusivamente por aviso consolidado y valida el PDF por contenido."""

    def __init__(self, gmail_service: GmailService | None = None):
        self.gmail_service = gmail_service or GmailService()

    def run(self, registro: LaPositivaRecord) -> LaPositivaWorkflowResult:
        try:
            self.gmail_service.connect()
            selected = self._search_and_select_by_notice(registro)
            if selected is None:
                return LaPositivaWorkflowResult(
                    success=False,
                    status="PDF_NO_ENCONTRADO_GMAIL",
                    message=(
                        f"No se encontró un PDF La Positiva válido buscando exclusivamente "
                        f"por el aviso {registro.aviso_limpio}."
                    ),
                    aviso_original=registro.aviso_original,
                    aviso_limpio=registro.aviso_limpio,
                    poliza_certf=registro.poliza_certf,
                    cliente=registro.cliente,
                )
            return selected
        except Exception as exc:
            return LaPositivaWorkflowResult(
                success=False,
                status="ERROR_PREPARANDO_LA_POSITIVA",
                message="Ocurrió un error preparando el PDF La Positiva.",
                aviso_original=registro.aviso_original,
                aviso_limpio=registro.aviso_limpio,
                poliza_certf=registro.poliza_certf,
                cliente=registro.cliente,
                error=str(exc),
            )

    def _search_and_select_by_notice(self, registro: LaPositivaRecord) -> LaPositivaWorkflowResult | None:
        """Busca Gmail únicamente por el aviso limpio; nunca amplía la búsqueda por póliza."""
        messages: dict[str, dict] = {}
        key = registro.aviso_limpio

        # Se intenta primero la coincidencia entre comillas y luego la forma simple,
        # pero ambas consultas usan EXCLUSIVAMENTE el aviso.
        for query in (f'"{key}"', str(key)):
            for item in self.gmail_service.buscar_correos(query) or []:
                if item.get("id"):
                    messages[item["id"]] = item
            if messages:
                break

        for item in messages.values():
            full = self.gmail_service.obtener_correo(item["id"])
            for candidate in self._pdf_candidates(full):
                temp = Path(
                    descargar_pdf(
                        self.gmail_service.service,
                        item["id"],
                        candidate["attachment_id"],
                        candidate["filename"],
                        local_filename=f"_tmp_la_positiva_{item['id']}_{candidate['order']}.pdf",
                    )
                )
                try:
                    # El extractor valida que el aviso consolidado realmente esté
                    # dentro del PDF. Un adjunto incorrecto se descarta.
                    data = extraer_datos_pdf_la_positiva(temp, registro)

                    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
                    target = DOWNLOAD_DIR / f"{registro.poliza_certf}_{registro.aviso_limpio}.pdf"
                    if target.exists() and target != temp:
                        target.unlink()
                    if temp != target:
                        temp.replace(target)

                    # Solo el correo cuyo PDF fue validado se marca como leído.
                    self.gmail_service.marcar_como_leido(item["id"])
                    return LaPositivaWorkflowResult(
                        success=True,
                        status="PDF_LA_POSITIVA_PREPARADO",
                        message="PDF La Positiva validado por aviso exacto.",
                        aviso_original=registro.aviso_original,
                        aviso_limpio=registro.aviso_limpio,
                        poliza_certf=data.poliza_certf,
                        cliente=data.cliente or registro.cliente,
                        documento=data.ruc,
                        pdf_path=target,
                        pdf_data=data,
                    )
                except Exception:
                    # No conservar temporales de candidatos incorrectos.
                    try:
                        if temp.exists():
                            temp.unlink()
                    except OSError:
                        pass
                    continue

        return None

    def _pdf_candidates(self, message: dict) -> list[dict]:
        payload = message.get("payload", {})
        candidates: list[dict] = []
        for order, part in enumerate(self.gmail_service._iterar_partes(payload.get("parts", []))):
            if part.get("mimeType") != "application/pdf":
                continue
            attachment_id = part.get("body", {}).get("attachmentId")
            if not attachment_id:
                continue
            candidates.append({
                "attachment_id": attachment_id,
                "filename": part.get("filename") or f"la_positiva_{order}.pdf",
                "order": order,
            })
        return candidates

    @staticmethod
    def _read_pdf(path: Path) -> str:
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
