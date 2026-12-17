from __future__ import annotations

import re
from pathlib import Path

from app.core.reference_code import contiene_referencia_exacta
from app.core.pdf_text_cache import extract_pdf_text


def extraer_texto_pdf(path: str | Path) -> str:
    return extract_pdf_text(Path(path), mode="plain")


def pdf_contiene_aviso(
    path: str | Path,
    aviso_limpio: str,
    prefijo: str,
) -> bool:
    """Valida el aviso exacto dentro del contenido del PDF.

    Tolera saltos de línea, espacios y guiones introducidos por el extractor PDF,
    pero no acepta números parciales ni avisos distintos.
    """
    texto = extraer_texto_pdf(path)
    if not texto:
        return False

    aviso = str(aviso_limpio).strip()
    if not aviso.isdigit():
        return contiene_referencia_exacta(texto, aviso)

    numero = re.escape(aviso)
    partes_prefijo = [re.escape(p) for p in re.split(r"[-\s]+", prefijo.strip()) if p]
    prefijo_pattern = r"\s*[-_–—]?\s*".join(partes_prefijo)

    pattern = rf"(?<![A-Z0-9]){prefijo_pattern}\s*[-_–—]?\s*{numero}(?!\d)"
    return re.search(pattern, texto, re.IGNORECASE) is not None
