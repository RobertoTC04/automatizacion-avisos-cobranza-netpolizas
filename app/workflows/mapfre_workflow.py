from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.gmail.gmail_service import GmailService
from app.gmail.mapfre_pdf_selector import (
    seleccionar_pdf_mapfre_desde_mensaje,
)
from app.models.mapfre import MapfreRecord
from app.models.mapfre_pdf_data import MapfrePdfData


@dataclass
class MapfreWorkflowResult:
    success: bool
    status: str
    message: str
    aviso_original: str
    aviso_limpio: str

    poliza_certf: str | None = None
    cliente: str | None = None
    documento: str | None = None

    pdf_path: Path | None = None
    pdf_data: MapfrePdfData | None = None
    error: str | None = None


class MapfreWorkflow:
    """Preparación segura MAPFRE: Gmail, PDF exacto y datos legibles."""

    def __init__(self, gmail_service: GmailService | None = None):
        self.gmail_service = gmail_service or GmailService()

    def run(self, registro: MapfreRecord) -> MapfreWorkflowResult:
        try:
            self.gmail_service.connect()

            messages_by_id = {}
            for query in (
                f'"{registro.aviso_limpio}"',
                registro.aviso_limpio,
            ):
                for item in self.gmail_service.buscar_correos(query) or []:
                    message_id = item.get("id")
                    if message_id:
                        messages_by_id[message_id] = item

                if messages_by_id:
                    break

            if not messages_by_id:
                return MapfreWorkflowResult(
                    success=False,
                    status="PDF_NO_ENCONTRADO_GMAIL",
                    message=(
                        "No se encontró en Gmail un correo para el aviso "
                        f"{registro.aviso_limpio}."
                    ),
                    aviso_original=registro.aviso_original,
                    aviso_limpio=registro.aviso_limpio,
                    poliza_certf=registro.poliza_certf,
                    cliente=registro.cliente,
                )

            for item in messages_by_id.values():
                full_message = self.gmail_service.obtener_correo(item["id"])
                selected = seleccionar_pdf_mapfre_desde_mensaje(
                    self.gmail_service.service,
                    full_message,
                    registro,
                )

                if selected is None:
                    continue

                pdf_path, pdf_data = selected

                # El selector MAPFRE ya verificó el aviso exacto y renombró el
                # PDF. Los demás mensajes candidatos permanecen sin cambios.
                self.gmail_service.marcar_como_leido(item["id"])

                return MapfreWorkflowResult(
                    success=True,
                    status="PDF_MAPFRE_PREPARADO",
                    message=(
                        "PDF MAPFRE seleccionado mediante el aviso exacto "
                        "y renombrado correctamente."
                    ),
                    aviso_original=registro.aviso_original,
                    aviso_limpio=registro.aviso_limpio,
                    poliza_certf=pdf_data.poliza_certf,
                    cliente=pdf_data.cliente or registro.cliente,
                    documento=pdf_data.ruc,
                    pdf_path=pdf_path,
                    pdf_data=pdf_data,
                )

            return MapfreWorkflowResult(
                success=False,
                status="PDF_NO_ENCONTRADO_GMAIL",
                message=(
                    "Se revisaron los PDF encontrados, pero ninguno contiene "
                    f"el aviso exacto {registro.aviso_limpio}."
                ),
                aviso_original=registro.aviso_original,
                aviso_limpio=registro.aviso_limpio,
                poliza_certf=registro.poliza_certf,
                cliente=registro.cliente,
            )

        except Exception as exc:
            return MapfreWorkflowResult(
                success=False,
                status="ERROR_PREPARANDO_MAPFRE",
                message="Ocurrió un error preparando el PDF MAPFRE.",
                aviso_original=registro.aviso_original,
                aviso_limpio=registro.aviso_limpio,
                poliza_certf=registro.poliza_certf,
                cliente=registro.cliente,
                error=str(exc),
            )
