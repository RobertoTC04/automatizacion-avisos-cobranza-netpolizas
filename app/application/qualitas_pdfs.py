"""Quálitas: ordena los PDFs subidos antes de ejecutar.

Se suben juntos (sueltos o en .zip) dos tipos de PDF:
- Aviso (boleta/factura del recibo): "PAGO DE PÓLIZA ..., RECIBO ...".
- Póliza (Póliza de Seguro Vehicular): trae la placa y los datos del vehículo.

Aquí:
1. Se separan los PDFs de póliza de los de aviso.
2. Las filas con Recibo 0000000000 (aviso provisional PEND-<póliza>) toman el
   recibo real del PDF del aviso de esa póliza.
3. Cada fila queda con su PDF de póliza y los datos del vehículo, para subir el
   PDF de la póliza al aviso y registrar la placa en Extracto.

Devuelve solo los PDFs de aviso, que siguen el camino normal (se unen por recibo).
"""

import re
import shutil
from pathlib import Path
from typing import Any

from app.core.logger import logger
from app.core.paths import DOWNLOADS as DOWNLOAD_DIR
from app.core.pdf_text_cache import extract_pdf_text
from app.extractors.qualitas_pdf_extractor import extraer_datos_pdf_qualitas
from app.extractors.qualitas_poliza_pdf_extractor import es_pdf_poliza_qualitas, extraer_poliza_qualitas
from app.extractors.qualitas_text_extractor import recibo_pendiente


def preparar_pdfs_qualitas(records: list[Any], pdf_paths: list[Path]) -> tuple[list[Path], list[str]]:
    """Devuelve (PDFs de aviso, mensajes para el registro del proceso)."""
    mensajes: list[str] = []
    avisos: list[Path] = []
    polizas: dict[str, tuple[Path, Any]] = {}
    boletas: list[tuple[Path, Any]] = []

    for pdf_path in pdf_paths:
        try:
            texto = extract_pdf_text(pdf_path, mode="plain")
        except Exception:
            avisos.append(pdf_path)
            continue
        if es_pdf_poliza_qualitas(texto):
            try:
                datos = extraer_poliza_qualitas(pdf_path)
                polizas[datos.poliza_certf] = (pdf_path, datos)
                logger.info(
                    "PDF de póliza {}: póliza {} | placa {}", pdf_path.name, datos.poliza_certf, datos.placa
                )
            except Exception as error:
                mensajes.append(f"{pdf_path.name}: parece una póliza pero no se pudo leer ({error}).")
            continue
        avisos.append(pdf_path)
        try:
            boletas.append((pdf_path, extraer_datos_pdf_qualitas(pdf_path)))
        except Exception:
            pass  # Lo revisa el paso normal (se une por recibo).

    # Recibo 0000000000: se toma el recibo real del PDF del aviso de esa póliza.
    usados = {str(getattr(r, "aviso_limpio", "")) for r in records if not recibo_pendiente(r)}
    for registro in records:
        if not recibo_pendiente(registro):
            continue
        candidatas = [
            datos for _, datos in boletas
            if datos.poliza_certf == registro.poliza_certf and datos.aviso_limpio not in usados
        ]
        if not candidatas:
            mensajes.append(
                f"Póliza {registro.poliza_certf}: la liquidación trae Recibo 0000000000 y no se subió "
                "su PDF del aviso; esa fila no se carga."
            )
            continue
        if len(candidatas) > 1:
            mensajes.append(
                f"Póliza {registro.poliza_certf}: hay {len(candidatas)} PDFs de aviso para la fila con "
                f"Recibo 0000000000; se usa el recibo {candidatas[0].aviso_limpio}."
            )
        recibo = candidatas[0].aviso_limpio
        logger.info("Póliza {}: Recibo 0000000000 -> recibo real {} (del PDF del aviso).", registro.poliza_certf, recibo)
        registro.aviso_original = registro.aviso_limpio = recibo
        usados.add(recibo)

    # Cada fila con su PDF de póliza y los datos del vehículo.
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    for registro in records:
        encontrado = polizas.get(str(getattr(registro, "poliza_certf", "")))
        if not encontrado:
            continue
        origen, datos = encontrado
        nombre = re.sub(r"[^A-Za-z0-9._-]+", "_", f"POLIZA_{datos.poliza_certf}.pdf")
        destino = DOWNLOAD_DIR / nombre
        if Path(origen).resolve() != destino.resolve():
            shutil.copy2(origen, destino)
        registro.poliza_pdf_path = destino
        registro.vehiculo = datos

    sin_fila = [p for p in polizas if not any(str(getattr(r, "poliza_certf", "")) == p for r in records)]
    if sin_fila:
        mensajes.append("PDFs de póliza sin fila en la liquidación: " + ", ".join(sin_fila))
    return avisos, mensajes
