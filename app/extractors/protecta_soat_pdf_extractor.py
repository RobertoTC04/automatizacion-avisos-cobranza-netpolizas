"""Lectura de la boleta/factura Protecta SOAT (se descarga de la plataforma).

Ejemplo (boleta B005-844556, archivo 20517207331-03-B005-844556.pdf):
    Cliente PEREZ GOMEZ JUAN CARLOS   DNI : 19993402
    Fecha de Emisión 12-06-2026   Fecha de Vencimiento 12-06-2026
    Producto : SOAT   Póliza : 5002093701
    Vigencia Del 12/06/2026 al 12/06/2027   Placa: F7U869
    Total Valor de Venta - Operaciones Gravadas: 133.90  IGV: 24.10  Importe Total: 158.00

Se toman: comprobante (B005-844556), póliza, vigencia, emisión, DNI (boleta)
o RUC (factura) del cliente y moneda. La placa ya viene en la liquidación. La prima, el % y la comisión
salen de la liquidación.
"""

import re
from pathlib import Path

from app.core.number_parser import parse_decimal_number
from app.core.pdf_text_cache import extract_pdf_text
from app.models.protecta_pdf_data import ProtectaPdfData


RUC_PROTECTA = "20517207331"
_FECHA_GUION = r"(\d{2}-\d{2}-\d{4})"
_FECHA = r"(\d{2}/\d{2}/\d{4})"


def _buscar(patron: str, texto: str) -> str | None:
    match = re.search(patron, texto, re.IGNORECASE)
    return " ".join(match.group(1).split()) if match else None


def _con_barras(fecha: str | None) -> str | None:
    return fecha.replace("-", "/") if fecha else None


def es_pdf_protecta_soat(texto: str) -> bool:
    plano = " ".join(texto.split())
    return bool(re.search(r"SOAT\s*Producto|Producto\s*:\s*SOAT", plano, re.IGNORECASE)) and bool(
        re.search(r"\b[BF]\d{3}-\d+", plano)
    )


def extraer_datos_pdf_protecta_soat(pdf_path: str | Path) -> ProtectaPdfData:
    pdf_path = Path(pdf_path)
    texto = extract_pdf_text(pdf_path, mode="plain")
    plano = " ".join(texto.split())

    if not es_pdf_protecta_soat(texto):
        raise ValueError(f"{pdf_path.name} no es una boleta/factura SOAT de Protecta")

    comprobante = _buscar(r"\b([BF]\d{3}-\d+)\b", plano)
    poliza = _buscar(r"(\d{8,12})\s*:\s*P.liza", plano) or _buscar(r"P.liza\s*:\s*(\d{8,12})", plano)
    vigencia = re.search(rf"Vigencia\s+Del\s+{_FECHA}\s+al\s+{_FECHA}", plano, re.IGNORECASE)
    emision = _con_barras(
        _buscar(rf"{_FECHA_GUION}\s*Fecha\s+de\s+Emisi", plano)
        or _buscar(rf"Fecha\s+de\s+Emisi.n\s*:?\s*{_FECHA_GUION}", plano)
    )

    faltan = [
        nombre
        for nombre, valor in (
            ("comprobante", comprobante),
            ("póliza", poliza),
            ("vigencia", vigencia),
            ("fecha de emisión", emision),
        )
        if not valor
    ]
    if faltan:
        raise ValueError(f"El PDF SOAT {pdf_path.name} no trae: {', '.join(faltan)}.")

    # El documento del cliente va solo en su línea (8 dígitos DNI, 11 RUC);
    # el RUC de Protecta (emisor) se descarta.
    documentos = [
        numero
        for numero in re.findall(r"^\s*(\d{8}|\d{11})\s*$", texto, re.MULTILINE)
        if numero != RUC_PROTECTA
    ]
    if not documentos:
        documentos = [
            numero
            for numero in re.findall(r"\b(?:DNI|RUC)\s*:\s*(\d{8}|\d{11})\b", plano, re.IGNORECASE)
            if numero != RUC_PROTECTA
        ]

    cliente = _buscar(r"Cliente\s+(.+?)\s*:", plano)
    neta = _buscar(r"Operaciones\s+Gravadas\s*:\s*([\d.,]+)", plano)
    total = _buscar(r"Importe\s+Total\s*:\s*([\d.,]+)", plano)
    moneda = "US$" if re.search(r"\bUSD\d{2}-\d{2}-\d{4}|D.LARES", plano, re.IGNORECASE) else "S/."

    return ProtectaPdfData(
        aviso_original=comprobante,
        aviso_limpio=comprobante.split("-", 1)[1],
        poliza_certf=poliza,
        fecha_emision=emision,
        vigencia_inicio=vigencia.group(1),
        vigencia_fin=vigencia.group(2),
        moneda=moneda,
        prima_total=parse_decimal_number(total) if total else None,
        cliente=cliente,
        ruc=documentos[0] if documentos else None,
        prima_neta=parse_decimal_number(neta) if neta else None,
    )
