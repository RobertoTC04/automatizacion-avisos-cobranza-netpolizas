import re
from pathlib import Path

from app.core.currency import detectar_moneda_pdf
from app.models.protecta_pdf_data import ProtectaPdfData
from app.core.logger import logger
from app.core.pdf_text_cache import extract_pdf_text
from app.core.reference_code import contiene_referencia_exacta, normalizar_referencia_compania


_DATE = r"\d{2}/\d{2}/\d{4}"


def extraer_texto_pdf(pdf_path: str | Path) -> str:
    pdf = Path(pdf_path)

    if not pdf.exists():
        raise FileNotFoundError(f"No existe el PDF: {pdf}")

    texto_completo = extract_pdf_text(pdf, mode="plain").strip()

    if not texto_completo:
        raise ValueError(f"No se pudo extraer texto del PDF: {pdf}")

    return texto_completo


def compactar_espacios(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip()


def _buscar_primero(texto: str, patrones: list[str], nombre_campo: str) -> str:
    for pattern in patrones:
        match = re.search(pattern, texto, re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(1).strip()
    raise ValueError(f"No se pudo extraer el campo '{nombre_campo}' del PDF Protecta.")


def convertir_float(valor: str) -> float:
    limpio = valor.strip().replace(" ", "")
    if "," in limpio and "." in limpio:
        if limpio.rfind(".") > limpio.rfind(","):
            limpio = limpio.replace(",", "")
        else:
            limpio = limpio.replace(".", "").replace(",", ".")
    elif "," in limpio:
        limpio = limpio.replace(",", ".")
    return float(limpio)


def extraer_aviso(texto: str, aviso_hint: str | None = None) -> tuple[str, str]:
    if aviso_hint and contiene_referencia_exacta(texto, aviso_hint):
        return normalizar_referencia_compania(aviso_hint, "AC-SCTR")

    # Tolera PDF histórico y facturas ComprobantePago con saltos entre AC-SCTR.
    match = re.search(
        r"AC\s*[-_–—]?\s*SCTR\s*[-_–—]?\s*(\d+)(?!\d)",
        texto,
        re.IGNORECASE,
    )
    if not match:
        raise ValueError("No se pudo extraer el campo 'aviso_original' del PDF Protecta.")

    aviso_limpio = match.group(1)
    return f"AC-SCTR-{aviso_limpio}", aviso_limpio


def extraer_poliza_contrato(texto: str) -> str:
    texto = compactar_espacios(texto)
    return _buscar_primero(
        texto,
        [
            r"Contrato\s*:\s*(\d+)",
            r"(\d+)\s*Contrato\s*:",
            r"P[oó]liza\s*(?:N[°º.]?|Nro\.?)?\s*:?\s*(\d+)",
        ],
        "poliza_certf",
    )


def extraer_fecha_emision(texto: str) -> str:
    texto = compactar_espacios(texto)
    return _buscar_primero(
        texto,
        [
            rf"Fecha\s+de\s+Emisi[oó]n\s*:\s*({_DATE})",
            rf"FECHA\s*:\s*({_DATE})",
            rf"({_DATE})\s*Fecha\s+de\s+Emisi[oó]n\s*:",
        ],
        "fecha_emision",
    )


def extraer_vigencia(texto: str) -> tuple[str, str]:
    texto = compactar_espacios(texto)
    patrones = [
        # Formato semántico histórico: "Vigencia: Desde 01/01/2026 hasta 31/01/2026"
        rf"Vigencia\s*:\s*Desde\s*({_DATE})\s*hasta\s*({_DATE})",
        # Facturas electrónicas / ComprobantePago: "Vigencia: 04/08/2026 al 03/09/2026"
        rf"Vigencia\s*:\s*({_DATE})\s*(?:al|hasta)\s*({_DATE})",
        # Variantes con guion usadas en otros layouts.
        rf"Vigencia\s*:\s*({_DATE})\s*[-–—]\s*({_DATE})",
        # pypdf puede devolver el valor antes de la etiqueta.
        rf"({_DATE})\s*(?:al|hasta|[-–—])\s*({_DATE})\s*Vigencia\s*:",
    ]
    for pattern in patrones:
        match = re.search(pattern, texto, re.IGNORECASE)
        if match:
            return match.group(1), match.group(2)
    raise ValueError("No se pudo extraer la vigencia del PDF Protecta.")


def extraer_prima_total(texto: str) -> float | None:
    texto = compactar_espacios(texto)
    patrones = [
        r"PRIMA\s+TOTAL\s*:?\s*([\d.,]+)",
        r"Importe\s+Total\s*:?\s*([\d.,]+)",
    ]
    for pattern in patrones:
        match = re.search(pattern, texto, re.IGNORECASE)
        if match:
            return convertir_float(match.group(1))

    logger.warning("No se pudo extraer el campo opcional 'prima_total' del PDF Protecta.")
    return None


def extraer_prima_neta(texto: str) -> float | None:
    """Prima sin IGV del aviso ("PRIMA COMERCIAL 86.44"). Opcional.

    Con liquidación la prima neta sale del TXT; este dato se usa en la entrada
    "PDF de avisos" (sin liquidación).
    """
    match = re.search(r"PRIMA\s+COMERCIAL\s*:?\s*([\d.,]+)", compactar_espacios(texto), re.IGNORECASE)
    return convertir_float(match.group(1)) if match else None


def extraer_cliente_ruc(texto: str) -> tuple[str | None, str | None]:
    """Contratante y su DNI/RUC. Opcionales (con liquidación salen del TXT)."""
    match = re.search(
        r"Contratante\s*:\s*(.+?)\s+DNI/RUC\s*:\s*(\d{8,11})",
        compactar_espacios(texto),
        re.IGNORECASE,
    )
    if not match:
        return None, None
    return " ".join(match.group(1).split()), match.group(2)


def extraer_datos_pdf_protecta(
    pdf_path: str | Path,
    aviso_hint: str | None = None,
) -> ProtectaPdfData:
    texto = extraer_texto_pdf(pdf_path)

    aviso_original, aviso_limpio = extraer_aviso(texto, aviso_hint=aviso_hint)
    poliza_certf = extraer_poliza_contrato(texto)
    fecha_emision = extraer_fecha_emision(texto)
    vigencia_inicio, vigencia_fin = extraer_vigencia(texto)
    prima_total = extraer_prima_total(texto)
    cliente, ruc = extraer_cliente_ruc(texto)

    datos = ProtectaPdfData(
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        poliza_certf=poliza_certf,
        fecha_emision=fecha_emision,
        vigencia_inicio=vigencia_inicio,
        vigencia_fin=vigencia_fin,
        moneda=detectar_moneda_pdf(texto),
        prima_total=prima_total,
        cliente=cliente,
        ruc=ruc,
        prima_neta=extraer_prima_neta(texto),
    )

    logger.success(f"Datos PDF Protecta extraídos: {datos}")
    return datos
