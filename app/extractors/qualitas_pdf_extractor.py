"""Lectura de la boleta/factura Quálitas de un recibo (el "aviso").

Ejemplo (boleta BA02-786700):
    DNI: 14193611                       Fecha Emisión: 2026-11-03
    Moneda: DOLAR AMERICANO
    PAGO DE PÓLIZA 0050979338, RECIBO 0009645118, CUOTA 01, INCISO 0001,
    PLACA: ABC123, SERIE: XXXDEMO0000000004, INICIO VIGENCIA: 20/10/2026,
    FINAL VIGENCIA: 20/10/2027, TIPO SEGURO: AMPLIA, SUMA ASEGURADA: 43200.

Se toman: póliza, recibo, vigencia, emisión, moneda, DNI/RUC y nombre del
cliente, tipo de seguro (-> producto) y placa/serie del vehículo.
La prima de la boleta es de una sola cuota: la prima neta sale de la liquidación.
"""

import re
from pathlib import Path

from app.core.number_parser import parse_decimal_number
from app.core.pdf_text_cache import extract_pdf_text
from app.models.qualitas import QualitasPdfData, producto_qualitas


RUC_QUALITAS = "20553157014"


def _buscar(patron: str, texto: str) -> str | None:
    match = re.search(patron, texto, re.IGNORECASE)
    return " ".join(match.group(1).split()) if match else None


def _fecha_ddmmaaaa(valor: str | None) -> str | None:
    if not valor:
        return None
    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", valor)
    if iso:
        return f"{iso.group(3)}/{iso.group(2)}/{iso.group(1)}"
    return valor


def _moneda(texto: str) -> str:
    moneda = (_buscar(r"Moneda\s*:\s*([A-ZÁÉÍÓÚ ]{3,30}?)(?:\s{2,}|\n|$)", texto) or "").upper()
    if "SOL" in moneda:
        return "S/."
    return "US$"


def extraer_datos_pdf_qualitas(pdf_path: str | Path) -> QualitasPdfData:
    pdf_path = Path(pdf_path)
    plano = extract_pdf_text(pdf_path, mode="plain")
    texto = " ".join(plano.split())

    poliza = _buscar(r"P.LIZA\s*:?\s*(\d{8,12})", texto)
    recibo = _buscar(r"RECIBO\s*:?\s*(\d{8,12})", texto)
    inicio = _buscar(r"INICIO\s+(?:DE\s+)?VIGENCIA\s*:\s*(\d{2}/\d{2}/\d{4})", texto)
    fin = _buscar(r"FINAL\s+(?:DE\s+)?VIGENCIA\s*:\s*(\d{2}/\d{2}/\d{4})", texto)
    emision = _fecha_ddmmaaaa(
        _buscar(r"Fecha\s+(?:de\s+)?Emisi.n\s*:?\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})", texto)
    )
    faltan = [
        nombre
        for nombre, valor in (
            ("póliza", poliza),
            ("recibo", recibo),
            ("inicio de vigencia", inicio),
            ("fin de vigencia", fin),
            ("fecha de emisión", emision),
        )
        if not valor
    ]
    if faltan:
        raise ValueError(f"El PDF Quálitas {pdf_path.name} no trae: {', '.join(faltan)}.")

    # El RUC de Quálitas (emisor) sale primero; el del cliente es el otro.
    documentos = [
        numero
        for numero in re.findall(r"\b(?:DNI|RUC)\s*:\s*(\d{8,11})", texto, re.IGNORECASE)
        if numero != RUC_QUALITAS
    ]
    documento = documentos[0] if documentos else None
    cliente = _buscar(r"Se.ores\s*:\s*(.+?)\s+Direcci.n\s*:", texto)

    tipo_seguro = _buscar(r"TIPO\s+(?:DE\s+)?SEGURO\s*:\s*([A-ZÁÉÍÓÚÑ /]+?)\s*,", texto)
    placa = _buscar(r"PLACA\s*:\s*([A-Z0-9-]+)", texto)
    serie = _buscar(r"SERIE\s*:\s*([A-Z0-9-]+)", texto)
    descripcion = ", ".join(
        parte for parte in (f"PLACA {placa}" if placa else "", f"SERIE {serie}" if serie else "") if parte
    ) or None

    total = _buscar(r"Importe\s+Total(?:\s+de\s+la\s+Venta)?\s*\$?\s*(?:S/\.?|US\$|\$)?\s*([\d.,]+)", texto)
    # Valor sin IGV del recibo (solo se usa en la entrada "PDF de avisos", sin liquidación).
    neta = _buscar(r"Total\s+(?:Venta|Op\.?)\s+Gravada\s*(?:S/\.?|US\$|\$)?\s*([\d.,]+)", texto)
    comprobante = _buscar(r"\b([BF][A-Z0-9]{3}\s*-\s*\d{3,})\b", texto)

    return QualitasPdfData(
        aviso_original=recibo,
        aviso_limpio=recibo,
        poliza_certf=poliza,
        fecha_emision=emision,
        vigencia_inicio=inicio,
        vigencia_fin=fin,
        moneda=_moneda(plano),
        prima_total=parse_decimal_number(total) if total else None,
        prima_neta=parse_decimal_number(neta) if neta else None,
        cliente=cliente,
        ruc=documento,
        producto=producto_qualitas(tipo_seguro),
        tipo_seguro=tipo_seguro,
        descripcion=descripcion,
        comprobante=comprobante.replace(" ", "") if comprobante else None,
    )
