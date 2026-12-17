from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from app.core.pdf_text_cache import extract_pdf_text


@dataclass(frozen=True)
class LaPositivaBoletaData:
    tipo_documento: str
    poliza: str
    aviso: str


def _textos_pdf(path: Path) -> tuple[str, str]:
    """Devuelve (texto_layout, texto_simple) reutilizando caché en memoria."""
    layout = extract_pdf_text(path, mode="layout")
    simple = extract_pdf_text(path, mode="plain")
    return layout, simple


def _normalizar(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip().upper()


def _solo_digitos(value: str | None) -> str | None:
    digits = re.sub(r"\D", "", str(value or ""))
    return digits or None


def _extraer_campo_layout(texto: str, etiquetas: list[str]) -> str | None:
    """Extrae un valor a la derecha de una etiqueta en texto con layout."""
    for etiqueta in etiquetas:
        # Se limita al resto de la misma línea para no capturar números de otro campo.
        pattern = rf"(?im){etiqueta}\s*:\s*([A-Z]*\s*\d+)"
        match = re.search(pattern, texto)
        if match:
            return match.group(1).strip()
    return None


def _extraer_etiqueta_numero(texto: str, etiquetas: list[str]) -> str | None:
    """Fallback para PDFs cuyo texto no conserva correctamente el layout."""
    for etiqueta in etiquetas:
        pattern = rf"{etiqueta}[ \t]*(?:N[ \t]*[°ºo]?[ \t]*)?[:#\-]?[ \t]*([A-Z]*[ \t]*\d[\d \t\-]*)"
        match = re.search(pattern, texto, re.I)
        if match:
            return _solo_digitos(match.group(1))
    return None


def _tipo_comprobante(*textos: str) -> str:
    normalizado = " ".join(_normalizar(texto) for texto in textos if texto)

    if re.search(r"\bBOLETA\s+DE\s+VENTA(?:\s+ELECTRONICA)?\b", normalizado):
        return "BOLETA DE VENTA"

    # Algunas emisiones pueden rotularse "FACTURA DE VENTA ELECTRONICA" y
    # otras simplemente "FACTURA ELECTRONICA".
    if re.search(r"\bFACTURA(?:\s+DE\s+VENTA)?(?:\s+ELECTRONICA)?\b", normalizado):
        return "FACTURA DE VENTA"

    raise ValueError(
        "El PDF no fue reconocido como BOLETA DE VENTA ni FACTURA DE VENTA."
    )


def extraer_boleta_la_positiva(path: str | Path) -> LaPositivaBoletaData:
    pdf = Path(path)
    if not pdf.exists():
        raise FileNotFoundError(f"No existe el PDF: {pdf}")

    texto_layout, texto_simple = _textos_pdf(pdf)
    tipo = _tipo_comprobante(texto_layout, texto_simple)

    # Estrategia principal: leer semánticamente los campos en su misma línea.
    poliza = _solo_digitos(
        _extraer_campo_layout(
            texto_layout,
            [r"P[ÓO]LIZA", r"NRO\.?\s*P[ÓO]LIZA", r"N[ÚU]MERO\s+DE\s+P[ÓO]LIZA"],
        )
    )
    aviso = _solo_digitos(
        _extraer_campo_layout(
            texto_layout,
            [r"N\s*[°ºO]?\s*CUP[ÓO]N", r"NRO\.?\s*CUP[ÓO]N", r"CUP[ÓO]N"],
        )
    )

    # Fallback para otros diseños/generaciones de comprobantes.
    if not poliza:
        poliza = _extraer_etiqueta_numero(
            texto_simple,
            [r"P[ÓO]LIZA", r"NRO\.?\s*P[ÓO]LIZA", r"N[ÚU]MERO\s+DE\s+P[ÓO]LIZA"],
        )
    if not aviso:
        aviso = _extraer_etiqueta_numero(
            texto_simple,
            [r"N[°ºO]?\s*CUP[ÓO]N", r"NRO\.?\s*CUP[ÓO]N", r"CUP[ÓO]N"],
        )

    if not poliza:
        raise ValueError("No se encontró el número de POLIZA en la boleta/factura.")
    if not aviso:
        raise ValueError("No se encontró el N° CUPON en la boleta/factura.")

    return LaPositivaBoletaData(
        tipo_documento=tipo,
        poliza=poliza,
        aviso=aviso,
    )


def validar_boleta_la_positiva(
    path: str | Path,
    *,
    poliza_esperada: str,
    aviso_esperado: str,
) -> LaPositivaBoletaData:
    data = extraer_boleta_la_positiva(path)
    poliza = _solo_digitos(poliza_esperada)
    aviso = _solo_digitos(aviso_esperado)

    if data.poliza != poliza:
        raise ValueError(
            f"La POLIZA del comprobante ({data.poliza}) no coincide con la póliza del registro ({poliza})."
        )
    if data.aviso != aviso:
        raise ValueError(
            f"El N° CUPON del comprobante ({data.aviso}) no coincide con el aviso del registro ({aviso})."
        )
    return data
