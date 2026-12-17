from __future__ import annotations

import re
import unicodedata


def _ascii(value: str | None) -> str:
    normalized = unicodedata.normalize("NFKD", value or "")
    normalized = "".join(c for c in normalized if not unicodedata.combining(c))
    return normalized.upper()


def detectar_moneda_pdf(text: str | None) -> str | None:
    #Detecta la moneda de un PDF de manera inteligente, considerando tanto la presencia de palabras clave como la estructura del texto.
    
    raw = text or ""
    normalized = _ascii(raw)

    # Campo explícito en la misma zona textual.
    explicit = re.search(
        r"\bMONEDA\b\s*[:\-]?\s*(?:\n\s*){0,2}"
        r"(SOLES?|S/?\.?|PEN|DOLARES?|US\$|USD)",
        normalized,
        flags=re.I,
    )
    if explicit:
        token = explicit.group(1).upper()
        return "US$" if ("DOLAR" in token or "USD" in token or "US$" in token) else "S/."

    # Muchos PDF tabulares extraen primero todas las etiquetas y luego todos
    # los valores. Un valor de moneda suele quedar como una línea independiente.
    standalone_dollar = re.search(r"(?m)^\s*(?:DOLARES?|USD|US\$)\s*$", normalized)
    standalone_soles = re.search(r"(?m)^\s*(?:SOLES?|PEN|S/?\.?)\s*$", normalized)
    if standalone_dollar and not standalone_soles:
        return "US$"
    if standalone_soles and not standalone_dollar:
        return "S/."

    # Referencias operativas de pago son evidencia secundaria válida.
    if re.search(r"\bMAPFRE\s+DOLARES?\b|\bCUENTA\s+[^\n]{0,30}\bDOLARES?\b", normalized):
        return "US$"
    if re.search(r"\bMAPFRE\s+SOLES?\b|\bCUENTA\s+[^\n]{0,30}\bSOLES?\b", normalized):
        return "S/."

    return None
