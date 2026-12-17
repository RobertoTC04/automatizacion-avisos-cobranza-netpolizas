from __future__ import annotations

import re
import unicodedata


_SOFT_HYPHENS = "\u00ad\u2010\u2011"


def clean_ocr_text(text: str) -> str:
    """Limpia errores superficiales sin reconstruir ni inventar datos.

    Conserva saltos de línea, signos negativos, porcentajes, diagonales y ceros
    iniciales. Solo normaliza caracteres invisibles, espacios y cortes seguros.
    """
    if not text:
        return ""

    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    for char in _SOFT_HYPHENS:
        normalized = normalized.replace(char, "-")

    # Une únicamente identificadores alfanuméricos cortados tras un guion.
    # Ejemplo: FA-F581-\n0005311674 -> FA-F581-0005311674
    normalized = re.sub(r"(?<=[A-Za-z0-9])-[ \t]*\n[ \t]*(?=[A-Za-z0-9])", "-", normalized)

    lines: list[str] = []
    blank_pending = False
    for raw_line in normalized.split("\n"):
        line = raw_line.replace("\t", " ")
        line = re.sub(r"[ ]{2,}", " ", line).strip()
        if not line:
            blank_pending = bool(lines)
            continue
        if blank_pending:
            lines.append("")
            blank_pending = False
        lines.append(line)

    return "\n".join(lines).strip()
