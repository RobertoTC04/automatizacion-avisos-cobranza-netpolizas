"""Lectura del PDF de la póliza Protecta Vida Ley Trabajadores
(condiciones particulares que se descargan de la plataforma).

- Primera hoja: PÓLIZA, VIGENCIA "Desde ... del dd/mm/aaaa Hasta ... del dd/mm/aaaa",
  contratante y RUC.
- Última hoja: la fecha de emisión está encima de las firmas
  "Protecta Security / Contratante / Fecha de Emisión".
- "Prima Comercial Total" (sin IGV) y "Prima Comercial Total más IGV".

El PDF no trae el número de factura (F014-...): se une con la fila de la
liquidación por póliza y, si hiciera falta, por prima.
"""

import re
from pathlib import Path

from pypdf import PdfReader

from app.models.protecta_pdf_data import ProtectaPdfData


_FECHA = r"(\d{2}/\d{2}/\d{4})"


def _monto_pdf(valor: str) -> float:
    """Importes del PDF: punto decimal y coma de miles ("1,237.64")."""
    return float(valor.replace(",", ""))


def _buscar(patron: str, texto: str, flags=re.IGNORECASE | re.DOTALL) -> str | None:
    match = re.search(patron, texto, flags)
    return match.group(1).strip() if match else None


def es_pdf_protecta_vida_ley(texto: str) -> bool:
    return bool(re.search(r"Vida\s+Ley\s+Trabajadores", texto, re.IGNORECASE)) and bool(
        re.search(r"P.LIZA\s*:\s*\d", texto)
    )


def extraer_fecha_emision_vida_ley(texto_ultima_hoja: str) -> str | None:
    # La fecha va justo antes de la fila de firmas que termina en "Fecha de Emisión".
    corte = re.search(r"Protecta\s+Security\s+Contratante\s+Fecha\s+de\s+Emisi", texto_ultima_hoja)
    previo = texto_ultima_hoja[: corte.start()] if corte else texto_ultima_hoja
    fechas = re.findall(_FECHA, previo)
    return fechas[-1] if fechas else None


def extraer_datos_pdf_protecta_vida_ley(pdf_path: Path) -> ProtectaPdfData:
    paginas = [pagina.extract_text() or "" for pagina in PdfReader(str(pdf_path)).pages]
    texto = "\n".join(paginas)

    if not es_pdf_protecta_vida_ley(texto):
        raise ValueError("no es un PDF de póliza Protecta Vida Ley Trabajadores")

    poliza = _buscar(r"P.LIZA\s*:\s*(\d{6,12})", texto)
    vigencia = re.search(
        rf"VIGENCIA\s*:\s*Desde.*?del\s+{_FECHA}\s+Hasta.*?del\s+{_FECHA}",
        texto,
        re.IGNORECASE | re.DOTALL,
    )
    emision = extraer_fecha_emision_vida_ley(paginas[-1]) or extraer_fecha_emision_vida_ley(texto)
    ruc = _buscar(r"\bRUC\s*:\s*(\d{11})", texto)
    cliente = _buscar(r"Raz.n\s+Social\s*:\s*([^\n]+)", texto)
    prima_neta = _buscar(r"Prima\s+Comercial\s+Total\s*:\s*S/\s*([\d.,]+)", texto)
    prima_total = _buscar(r"Prima\s+Comercial\s+Total\s+m.s\s+IGV\s*:\s*S/\s*([\d.,]+)", texto)

    faltantes = [
        nombre
        for nombre, valor in (
            ("póliza", poliza),
            ("vigencia", vigencia),
            ("fecha de emisión", emision),
            ("RUC", ruc),
        )
        if not valor
    ]
    if faltantes:
        raise ValueError("faltan datos en el PDF: " + ", ".join(faltantes))

    return ProtectaPdfData(
        aviso_original="",
        aviso_limpio="",
        poliza_certf=poliza,
        fecha_emision=emision,
        vigencia_inicio=vigencia.group(1),
        vigencia_fin=vigencia.group(2),
        moneda="S/." if re.search(r"MONEDA\s*:\s*Soles", texto, re.IGNORECASE) else None,
        prima_total=_monto_pdf(prima_total) if prima_total else None,
        cliente=" ".join(cliente.split()) if cliente else None,
        ruc=ruc,
        prima_neta=_monto_pdf(prima_neta) if prima_neta else None,
    )
