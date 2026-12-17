"""Entrada "PDF de avisos" de Sanitas: registros armados solo con los PDFs.

Se usa cuando todavía no hay liquidación de comisiones y hay que subir las
facturas igual. Cada PDF (proforma SCTR Salud, boleta/factura de Potestativo
Familiar o Plan Regular, o nota de crédito de Plan Regular) se convierte en
un registro con los datos del propio PDF.

Reglas de negocio:
- Fecha de pago = fecha de emisión de cada PDF.
- Sin datos de comisión (% e importe quedan vacíos). Al crear una póliza no
  se escribe el %; se deja el que NetPolizas pone al elegir ramo y producto.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from app.core.logger import logger
from app.extractors.sanitas_eps_pdf_extractor import extraer_datos_pdf_sanitas_eps
from app.extractors.sanitas_pdf_extractor import (
    compactar_espacios,
    extraer_datos_pdf_sanitas,
    extraer_texto_pdf,
    normalizar_texto,
)
from app.models.sanitas import SanitasRecord
from app.models.sanitas_eps import SanitasEpsRecord


@dataclass
class AvisosDesdePdf:
    registros: list = field(default_factory=list)
    pdf_paths: list[Path] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)


def _numero_comprobante(texto: str) -> str:
    """'Nro. B002 - 00885099' -> 'B002-00885099' (boleta, factura o nota de crédito)."""
    match = re.search(
        r"Nro\.\s*([A-Z]{1,2}\d{2,3})\s*-\s*(\d{4,})",
        compactar_espacios(texto),
        re.IGNORECASE,
    )
    return f"{match.group(1).upper()}-{match.group(2)}" if match else ""


def _es_nota_credito(texto: str) -> bool:
    return "NOTA DE CREDITO" in normalizar_texto(texto)


def _registro_sctr(pdf_path: Path) -> SanitasRecord:
    datos = extraer_datos_pdf_sanitas(pdf_path)
    registro = SanitasRecord(
        aviso_original=datos.aviso_original,
        aviso_limpio=datos.aviso_limpio,
        documento_legal="",
        ruc=datos.ruc or "",
        cliente=datos.cliente or "",
        prima_neta=float(datos.prima_neta or 0),
        comision=None,
        fecha_pago=datos.fecha_emision,
        ramo=datos.ramo,
        producto=datos.producto,
        tipo_documento="PROFORMA",
    )
    # Solo para mostrarla en la vista previa; el flujo usa la póliza del PDF.
    registro.poliza_certf = datos.poliza_certf
    return registro


def _registro_eps(pdf_path: Path, texto: str) -> SanitasEpsRecord:
    datos = extraer_datos_pdf_sanitas_eps(pdf_path)
    nota_credito = _es_nota_credito(texto)
    prima = float(datos.prima_neta or 0)
    return SanitasEpsRecord(
        aviso_original=datos.aviso_original,
        aviso_limpio=datos.aviso_limpio,
        documento_legal=_numero_comprobante(texto),
        ruc=datos.ruc or "",
        cliente=datos.cliente or "",
        # Una devolución resta: prima en negativo, igual que con la liquidación.
        prima_neta=-abs(prima) if nota_credito else prima,
        comision=None,
        fecha_pago=datos.fecha_emision,
        ramo=datos.ramo,
        producto=datos.producto,
        tipo_documento="NOTA DE CREDITO" if nota_credito else "COMPROBANTE",
        es_nota_credito=nota_credito,
        plan=datos.concepto,
        poliza_certf=datos.poliza_certf,
        vigencia_inicio=datos.vigencia_inicio,
        vigencia_fin=datos.vigencia_fin,
        prefijo_aviso=datos.aviso_original.split("-")[0],
    )


def registros_sanitas_desde_pdfs(pdf_paths: list[Path], nombres: list[str] | None = None) -> AvisosDesdePdf:
    """Lee cada PDF como SCTR Salud o como plan EPS, según lo que sea."""
    resultado = AvisosDesdePdf()
    vistos: set[str] = set()
    nombres = nombres or [p.name for p in pdf_paths]

    for pdf_path, nombre in zip(pdf_paths, nombres):
        try:
            texto = extraer_texto_pdf(pdf_path)
            if re.search(r"PF\s*-?\s*SCTR", texto, re.IGNORECASE):
                registro = _registro_sctr(pdf_path)
            else:
                registro = _registro_eps(pdf_path, texto)
        except Exception as error:
            logger.warning("No se pudo leer {} como aviso Sanitas: {}", nombre, error)
            mensaje = (
                f"{nombre}: no se reconoció como aviso Sanitas "
                "(proforma SCTR, boleta, factura o nota de crédito); no se cargará."
            )
            logger.warning(mensaje)
            resultado.advertencias.append(mensaje)
            continue

        if registro.aviso_limpio in vistos:
            resultado.advertencias.append(
                f"{nombre}: el aviso {registro.aviso_original} ya estaba en otro PDF; se usa una sola vez."
            )
            continue

        vistos.add(registro.aviso_limpio)
        resultado.registros.append(registro)
        resultado.pdf_paths.append(pdf_path)
        logger.info(
            "PDF {} -> aviso {} | {} / {} | prima {} | fecha pago {}",
            nombre,
            registro.aviso_original,
            registro.ramo,
            registro.producto,
            registro.prima_neta,
            registro.fecha_pago,
        )

    return resultado
