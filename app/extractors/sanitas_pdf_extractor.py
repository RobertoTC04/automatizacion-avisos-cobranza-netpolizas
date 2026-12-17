import re
import unicodedata
from pathlib import Path

from app.core.currency import detectar_moneda_pdf
from app.core.logger import logger
from app.core.pdf_text_cache import extract_pdf_text
from app.core.reference_code import contiene_referencia_exacta, normalizar_referencia_compania
from app.models.sanitas_pdf_data import SanitasPdfData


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
    """Une saltos/espacios de extracción PDF sin alterar números ni etiquetas."""
    return re.sub(r"\s+", " ", texto).strip()


def buscar_regex(pattern: str, texto: str, nombre_campo: str, flags: int = re.IGNORECASE) -> str:
    match = re.search(pattern, texto, flags)

    if not match:
        raise ValueError(f"No se pudo extraer el campo '{nombre_campo}' del PDF Sanitas.")

    return match.group(1).strip()


def _buscar_primero(texto: str, patrones: list[str], nombre_campo: str) -> str:
    for pattern in patrones:
        match = re.search(pattern, texto, re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(1).strip()
    raise ValueError(f"No se pudo extraer el campo '{nombre_campo}' del PDF Sanitas.")


def convertir_float(valor: str) -> float:
    limpio = valor.strip().replace(" ", "")
    if "," in limpio and "." in limpio:
        # Soporta tanto 1,234.56 como 1.234,56.
        if limpio.rfind(".") > limpio.rfind(","):
            limpio = limpio.replace(",", "")
        else:
            limpio = limpio.replace(".", "").replace(",", ".")
    elif "," in limpio:
        limpio = limpio.replace(",", ".")
    return float(limpio)


def normalizar_aviso_sanitas_pdf(aviso_raw: str) -> tuple[str, str]:
    # PDF puede extraerse con guiones, espacios o el texto del rótulo pegado
    # inmediatamente después del último dígito.
    match = re.search(r"PF\s*[- ]?\s*SCTR\s*[- ]?\s*(\d+)", aviso_raw, re.IGNORECASE)

    if not match:
        raise ValueError(f"No se pudo normalizar aviso Sanitas PDF: {aviso_raw}")

    aviso_limpio = match.group(1)
    aviso_original = f"PF-SCTR-{aviso_limpio}"
    return aviso_original, aviso_limpio


def normalizar_texto(valor: str) -> str:
    valor = unicodedata.normalize("NFKD", valor)
    valor = "".join(c for c in valor if not unicodedata.combining(c))
    valor = re.sub(r"\s+", " ", valor)
    return valor.strip().upper()


def inferir_ramo_producto_sanitas(*valores: str | None) -> tuple[str, str]:
    texto = " ".join(valor or "" for valor in valores)
    texto_normalizado = normalizar_texto(texto)

    if "SCTR" in texto_normalizado and "SALUD" in texto_normalizado:
        return "SCTR", "SALUD"

    raise ValueError(
        "No se pudo inferir ramo/producto Sanitas. "
        f"Texto analizado: {texto.strip()}"
    )


def extraer_aviso(texto: str, aviso_hint: str | None = None) -> tuple[str, str]:
    if aviso_hint and contiene_referencia_exacta(texto, aviso_hint):
        return normalizar_referencia_compania(aviso_hint, "PF-SCTR")

    # No se usa \b al final porque pypdf puede producir:
    # PF-SCTR-009301941Referencia de pago:
    match = re.search(
        r"PF\s*[- ]?\s*SCTR\s*[- ]?\s*\d+(?!\d)",
        texto,
        re.IGNORECASE,
    )
    if not match:
        raise ValueError("No se pudo extraer el campo 'aviso_original' del PDF Sanitas.")
    return normalizar_aviso_sanitas_pdf(match.group(0))


def extraer_poliza_contrato(texto: str) -> str:
    texto = compactar_espacios(texto)
    return _buscar_primero(
        texto,
        [
            r"Contrato\s*:\s*(\d{4,})(?![\d/])",
            r"(\d{4,})\s*Contrato\s*:",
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
        rf"Vigencia\s*:\s*Desde\s*({_DATE})\s*hasta\s*({_DATE})",
        rf"Vigencia\s*:\s*({_DATE})\s*[-–—]\s*({_DATE})",
        rf"({_DATE})\s*[-–—]\s*({_DATE})\s*Vigencia\s*:",
    ]
    for pattern in patrones:
        match = re.search(pattern, texto, re.IGNORECASE)
        if match:
            return match.group(1), match.group(2)
    raise ValueError("No se pudo extraer la vigencia del PDF Sanitas.")


def extraer_concepto_importes(texto: str) -> tuple[str | None, float | None, float | None, float | None]:
    texto = compactar_espacios(texto)
    # Formato histórico Sanitas.
    match = re.search(
        r"CONCEPTO\s+IMPORTE\s+(.+?)\s+([\d.,]+)\s+IGV\s+([\d.,]+)\s+TOTAL\s+([\d.,]+)",
        texto,
        re.IGNORECASE | re.DOTALL,
    )
    if match:
        concepto = " ".join(match.group(1).split())
        return (
            concepto,
            convertir_float(match.group(2)),
            convertir_float(match.group(3)),
            convertir_float(match.group(4)),
        )

    # Factura electrónica: los importes vienen en una tabla y los totales
    # están etiquetados por separado. Se usan esos rótulos, no posiciones.
    concepto_match = re.search(
        r"(SCTR\s+Salud(?:\s*\([^\n)]*\))?)",
        texto,
        re.IGNORECASE,
    )
    concepto = " ".join(concepto_match.group(1).split()) if concepto_match else None

    neta_match = re.search(
        r"Total\s+Valor\s+Venta\s*-\s*Op\.\s*Gravadas\s+([\d.,]+)",
        texto,
        re.IGNORECASE,
    )
    igv_match = re.search(r"I\.\s*G\.\s*V\.\s+([\d.,]+)", texto, re.IGNORECASE)
    total_match = re.search(r"Importe\s+Total\s+([\d.,]+)", texto, re.IGNORECASE)

    prima_neta = convertir_float(neta_match.group(1)) if neta_match else None
    igv = convertir_float(igv_match.group(1)) if igv_match else None
    prima_total = convertir_float(total_match.group(1)) if total_match else None

    if concepto is None and prima_neta is None and prima_total is None:
        logger.warning("No se pudo extraer concepto/importes del PDF Sanitas.")

    return concepto, prima_neta, igv, prima_total


def extraer_cliente_ruc(texto: str) -> tuple[str | None, str | None]:
    texto = compactar_espacios(texto)

    # Formato histórico.
    match = re.search(
        r"Contratante\s*:\s*(.+?)\s+DNI/RUC\s*:\s*(\d{8,11})",
        texto,
        re.IGNORECASE,
    )
    if match:
        return " ".join(match.group(1).split()), match.group(2).strip()

    # Factura electrónica / ComprobantePago. El cliente queda acotado por Dirección.
    cliente_match = re.search(
        r"Señor\(es\)\s*:\s*(.+?)\s+Direcci[oó]n\s*:",
        texto,
        re.IGNORECASE,
    )
    if not cliente_match:
        logger.warning("No se pudo extraer contratante del PDF Sanitas.")
        return None, None

    cliente = " ".join(cliente_match.group(1).split())
    tramo_cliente = texto[cliente_match.end(): cliente_match.end() + 800]
    ruc_match = re.search(r"\bRUC\s*:\s*(\d{8,11})", tramo_cliente, re.IGNORECASE)
    if not ruc_match:
        logger.warning("No se pudo extraer RUC del cliente del PDF Sanitas.")
        return cliente, None

    return cliente, ruc_match.group(1)


def extraer_datos_pdf_sanitas(
    pdf_path: str | Path,
    aviso_hint: str | None = None,
) -> SanitasPdfData:
    texto = extraer_texto_pdf(pdf_path)

    aviso_original, aviso_limpio = extraer_aviso(texto, aviso_hint=aviso_hint)
    poliza_certf = extraer_poliza_contrato(texto)
    fecha_emision = extraer_fecha_emision(texto)
    vigencia_inicio, vigencia_fin = extraer_vigencia(texto)

    rubro_match = re.search(r"Rubro\s*:\s*([^\n]+)", texto, re.IGNORECASE)
    rubro = rubro_match.group(1).strip() if rubro_match else None

    concepto, prima_neta, igv, prima_total = extraer_concepto_importes(texto)
    # También se analiza el documento completo para soportar facturas que no
    # incluyen el antiguo campo Rubro/Concepto.
    ramo, producto = inferir_ramo_producto_sanitas(rubro, concepto, texto)
    cliente, ruc = extraer_cliente_ruc(texto)

    datos = SanitasPdfData(
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        poliza_certf=poliza_certf,
        fecha_emision=fecha_emision,
        vigencia_inicio=vigencia_inicio,
        vigencia_fin=vigencia_fin,
        compania="SANITAS EPS",
        ramo=ramo,
        producto=producto,
        concepto=concepto,
        cliente=cliente,
        ruc=ruc,
        moneda=detectar_moneda_pdf(texto),
        prima_neta=prima_neta,
        igv=igv,
        prima_total=prima_total,
    )

    logger.success(f"Datos PDF Sanitas extraídos: {datos}")
    return datos
