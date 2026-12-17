from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.automation.avisos import buscar_aviso_y_abrir_primas
from app.automation.browser import BrowserManager
from app.automation.login import login
from app.automation.primas import buscar_aviso_en_primas_y_abrir_pdf
from app.automation.upload_pdf import subir_pdf_aviso_si_no_existe
from app.config import NETPOLIZAS_URL
from app.core.logger import logger
from app.extractors.la_positiva_boleta_extractor import validar_boleta_la_positiva


POLIZAS_URL = "https://netpolizas.com/admin/polizas"
BOLETA_DIR = Path("data/downloads")


@dataclass
class BoletaUploadRequest:
    poliza: str
    aviso: str
    path: Path
    compania: str | None = None
    ramo: str | None = None
    producto: str | None = None
    cliente: str | None = None


@dataclass
class BoletaUploadResult:
    poliza: str
    aviso: str
    success: bool
    status: str
    message: str
    saved_path: Path | None = None


class LaPositivaBoletaService:
    """Valida y sube comprobantes opcionales de registros exitosos La Positiva."""

    def execute(self, requests: list[BoletaUploadRequest]) -> list[BoletaUploadResult]:
        if not requests:
            return []

        prepared: list[tuple[BoletaUploadRequest, Path]] = []
        results: list[BoletaUploadResult] = []
        BOLETA_DIR.mkdir(parents=True, exist_ok=True)

        # Validar todos antes de abrir NetPolizas. Un archivo incorrecto no debe
        # impedir que los demás comprobantes válidos del lote puedan subirse.
        for item in requests:
            try:
                poliza_limpia = re.sub(r"\D", "", str(item.poliza or ""))
                aviso_limpio = re.sub(r"\D", "", str(item.aviso or ""))
                if not poliza_limpia or not aviso_limpio:
                    raise ValueError("Póliza o aviso inválido para asociar la boleta/factura.")
                validar_boleta_la_positiva(
                    item.path,
                    poliza_esperada=poliza_limpia,
                    aviso_esperado=aviso_limpio,
                )
                destino = BOLETA_DIR / f"BOLETA_{poliza_limpia}_{aviso_limpio}.pdf"
                item.poliza = poliza_limpia
                item.aviso = aviso_limpio
                shutil.copy2(item.path, destino)
                prepared.append((item, destino))
            except Exception as exc:
                results.append(
                    BoletaUploadResult(
                        poliza=item.poliza,
                        aviso=item.aviso,
                        success=False,
                        status="BOLETA_INVALIDA",
                        message=str(exc),
                    )
                )

        if not prepared:
            return results

        browser = BrowserManager()
        try:
            page = browser.start()
            page.goto(NETPOLIZAS_URL)
            login(page)

            for item, destino in prepared:
                try:
                    page.goto(POLIZAS_URL)
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(700)
                    existe = buscar_aviso_y_abrir_primas(
                        page,
                        item.aviso,
                        poliza=item.poliza,
                        compania=item.compania or "LA POSITIVA",
                        ramo=item.ramo,
                        producto=item.producto,
                        cliente=item.cliente,
                        preferir_vigencia_reciente=True,
                    )
                    if not existe:
                        raise ValueError(
                            "No se encontró de forma segura la póliza/aviso en NetPolizas para subir la boleta."
                        )

                    buscar_aviso_en_primas_y_abrir_pdf(page, item.aviso)
                    uploaded = subir_pdf_aviso_si_no_existe(page, str(destino))
                    if uploaded:
                        status = "BOLETA_SUBIDA"
                        message = "Boleta/factura subida correctamente. No es necesario volver a subirla."
                    else:
                        status = "BOLETA_YA_EXISTIA"
                        message = "La boleta/factura ya estaba registrada con ese nombre. No es necesario volver a subirla."

                    results.append(
                        BoletaUploadResult(
                            poliza=item.poliza,
                            aviso=item.aviso,
                            success=True,
                            status=status,
                            message=message,
                            saved_path=destino,
                        )
                    )
                except Exception as exc:
                    logger.exception(
                        f"Error subiendo boleta La Positiva: poliza={item.poliza} aviso={item.aviso}"
                    )
                    results.append(
                        BoletaUploadResult(
                            poliza=item.poliza,
                            aviso=item.aviso,
                            success=False,
                            status="ERROR_SUBIENDO_BOLETA",
                            message=str(exc),
                            saved_path=destino,
                        )
                    )
        finally:
            browser.close()

        return results
