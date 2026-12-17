from __future__ import annotations

import re


_CURRENCY_RE = re.compile(r"(?:S\s*/\s*\.?|US\$|USD|PEN)", re.IGNORECASE)


def parse_decimal_number(value: str | int | float | None) -> float:
    """Convierte importes provenientes de TXT/OCR a float sin asumir un único locale.
        Dicho de otra manera, ahora asume la "," como separador de miles y el "." como separador decimal.
        HsA pasó por aquí xd
    """
    if value is None:
        raise ValueError("No se puede convertir None a número")
    if isinstance(value, (int, float)):
        return float(value)

    raw = str(value).strip()
    if not raw:
        raise ValueError("No se puede convertir un valor vacío a número")

    negative_parentheses = raw.startswith("(") and raw.endswith(")")
    raw = raw.strip("()")
    raw = _CURRENCY_RE.sub("", raw)
    raw = raw.replace("%", "").replace("\u00a0", "").replace(" ", "")

    sign = -1.0 if negative_parentheses or raw.startswith("-") else 1.0
    raw = raw.lstrip("+-")
    raw = re.sub(r"[^0-9.,]", "", raw)
    if not raw or not re.search(r"\d", raw):
        raise ValueError(f"No se pudo convertir a número: {value!r}")

    comma_count = raw.count(",")
    dot_count = raw.count(".")

    if comma_count and dot_count:
        # El último separador es el decimal; los anteriores son miles.
        decimal_sep = "," if raw.rfind(",") > raw.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        raw = raw.replace(thousands_sep, "")
        if decimal_sep == ",":
            raw = raw.replace(",", ".")
    elif comma_count:
        raw = _normalize_single_separator(raw, ",")
    elif dot_count:
        raw = _normalize_single_separator(raw, ".")

    try:
        return sign * float(raw)
    except ValueError as exc:
        raise ValueError(f"No se pudo convertir a número: {value!r}") from exc


def _normalize_single_separator(raw: str, separator: str) -> str:
    parts = raw.split(separator)
    if len(parts) == 1:
        return raw

    # Si hay varios separadores y el último bloque tiene 1-2 dígitos,
    # el último es decimal y los anteriores son separadores de miles.
    if len(parts) > 2:
        if 1 <= len(parts[-1]) <= 2:
            integer_part = "".join(parts[:-1])
            return f"{integer_part}.{parts[-1]}"
        return "".join(parts)

    integer_part, fractional_part = parts

    # Dos decimales (o uno) es el caso monetario normal.
    if 1 <= len(fractional_part) <= 2:
        return f"{integer_part}.{fractional_part}"

    # Tres dígitos tras el separador suelen indicar miles: 6,695 / 6.695.
    if len(fractional_part) == 3 and integer_part:
        return integer_part + fractional_part

    # Fallback conservador: tratarlo como decimal.
    return f"{integer_part}.{fractional_part}"
