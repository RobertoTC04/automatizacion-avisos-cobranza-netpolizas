"""Lectura de la boleta/factura Sanitas de planes EPS (la que llega por Gmail).

Planes: Potestativo Familiar (boleta, cliente con DNI) y Plan Regular
(factura, cliente con RUC). SCTR Salud sigue en sanitas_pdf_extractor.py,
sin cambios; aquí solo se reutilizan sus funciones de lectura comunes.

Datos que se toman del PDF:
- Aviso: "Referencia de pago: EPS-00520524" -> se usan solo los números.
- Póliza: "Contrato: 50073287".
- Vigencia, fecha de emisión, montos y cliente.
- Plan: la descripción del comprobante ("Potestativo Familiar" / "Plan Regular").
"""

import re
from pathlib import Path

from app.core.currency import detectar_moneda_pdf
from app.core.logger import logger
from app.core.reference_code import contiene_referencia_exacta, normalizar_referencia_compania
from app.extractors.sanitas_pdf_extractor import (
    compactar_espacios,
    extraer_cliente_ruc,
    extraer_concepto_importes,
    extraer_fecha_emision,
    extraer_poliza_contrato,
    extraer_texto_pdf,
    extraer_vigencia,
    normalizar_texto,
)
from app.models.sanitas_eps import PLANES_SANITAS_EPS, PREFIJO_AVISO_SANITAS_EPS
from app.models.sanitas_pdf_data import SanitasPdfData


def extraer_aviso_eps(texto: str, aviso_hint: str | None = None) -> tuple[str, str]:
    """Aviso = "Referencia de pago": EPS-00520524 (boleta/factura) o
    F002-04155019 (devolución). Se devuelve (código completo, solo números)."""
    texto = compactar_espacios(texto)
    match = re.search(
        r"Referencia\s+de\s+pago\s*:\s*([A-Z]{1,4}\d{0,3})\s*-?\s*(\d{4,})(?!\d)",
        texto,
        re.IGNORECASE,
    )
    if match:
        prefijo = match.group(1).upper()
        return f"{prefijo}-{match.group(2)}", match.group(2)

    if aviso_hint and contiene_referencia_exacta(texto, aviso_hint):
        return normalizar_referencia_compania(aviso_hint, PREFIJO_AVISO_SANITAS_EPS)

    match = re.search(r"(?<![A-Z0-9])EPS\s*-?\s*(\d{6,})(?!\d)", texto, re.IGNORECASE)
    if not match:
        raise ValueError("No se pudo leer la Referencia de pago del PDF Sanitas.")
    return f"{PREFIJO_AVISO_SANITAS_EPS}-{match.group(1)}", match.group(1)


def inferir_plan_sanitas_eps(texto: str) -> tuple[str, str, str]:
    """Devuelve (plan, ramo, producto) según la descripción del comprobante."""
    # Sin espacios: algunos PDF traen "PlanRegular" pegado.
    texto_normalizado = normalizar_texto(texto).replace(" ", "")
    for plan, (ramo, producto) in PLANES_SANITAS_EPS.items():
        if plan.replace(" ", "") in texto_normalizado:
            return plan.title(), ramo, producto
    raise ValueError(
        "El PDF Sanitas no es de Potestativo Familiar ni de Plan Regular."
    )


def extraer_cliente_documento_eps(texto: str) -> tuple[str | None, str | None]:
    """Cliente y su documento: RUC (factura) o DNI (boleta)."""
    cliente, ruc = extraer_cliente_ruc(texto)
    if ruc:
        return cliente, ruc

    # Boleta: DNI de 8 dígitos. Una nota de crédito a empresa trae el RUC con el rótulo "DNI".
    dni_match = re.search(r"\bDNI\s*:\s*(\d{8}|\d{11})(?!\d)", compactar_espacios(texto), re.IGNORECASE)
    return cliente, dni_match.group(1) if dni_match else None


def extraer_datos_pdf_sanitas_eps(
    pdf_path: str | Path,
    aviso_hint: str | None = None,
) -> SanitasPdfData:
    texto = extraer_texto_pdf(pdf_path)

    aviso_original, aviso_limpio = extraer_aviso_eps(texto, aviso_hint=aviso_hint)
    poliza_certf = extraer_poliza_contrato(texto)
    fecha_emision = extraer_fecha_emision(texto)
    vigencia_inicio, vigencia_fin = extraer_vigencia(texto)
    plan, ramo, producto = inferir_plan_sanitas_eps(texto)
    _, prima_neta, igv, prima_total = extraer_concepto_importes(texto)
    cliente, documento = extraer_cliente_documento_eps(texto)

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
        concepto=plan,
        cliente=cliente,
        ruc=documento,
        moneda=detectar_moneda_pdf(texto),
        prima_neta=prima_neta,
        igv=igv,
        prima_total=prima_total,
    )

    logger.success(f"Datos PDF Sanitas EPS extraídos: {datos}")
    return datos
