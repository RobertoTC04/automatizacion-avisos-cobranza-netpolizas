"""Entrada "PDF de avisos" de Pacífico: registros armados solo con los PDFs.

Sirve cuando todavía no llega la liquidación de comisiones. Mismas reglas que
en Sanitas, Protecta y Quálitas:
- Fecha de pago = fecha de emisión del PDF.
- Prima neta = valor sin IGV del PDF (Op. Gravada / Prima Neta).
- Sin datos de comisión: al crear una póliza no se escribe el %; se deja el
  que NetPolizas pone. El % y el importe se corrigen cuando llegue la liquidación.
"""

from pathlib import Path

from app.core.logger import logger
from app.extractors.pacifico_pdf_extractor import extraer_datos_pdf_pacifico
from app.extractors.sanitas_avisos_pdf import AvisosDesdePdf
from app.models.pacifico import (
    COMPANIA_PACIFICO_EPS,
    COMPANIA_PACIFICO_SEGUROS,
    RUC_PACIFICO_EPS,
    RUC_PACIFICO_SEGUROS,
    PacificoRecord,
)


def _registro_pacifico(pdf_path: Path) -> PacificoRecord:
    datos = extraer_datos_pdf_pacifico(pdf_path)
    faltantes = [
        nombre
        for nombre, valor in (("prima", datos.prima_neta), ("fecha de emisión", datos.fecha_emision))
        if not valor
    ]
    if faltantes:
        raise ValueError("faltan datos en el PDF: " + ", ".join(faltantes))

    compania = datos.compania or COMPANIA_PACIFICO_SEGUROS
    es_eps = "EPS" in compania.upper()
    registro = PacificoRecord(
        aviso_original=datos.aviso_original,
        aviso_limpio=datos.aviso_limpio,
        poliza_certf=datos.poliza_certf,
        fecha_pago=datos.fecha_emision,
        prima_neta=float(datos.prima_neta),
        comision=None,
        compania=COMPANIA_PACIFICO_EPS if es_eps else compania,
        compania_ruc=RUC_PACIFICO_EPS if es_eps else RUC_PACIFICO_SEGUROS,
        ramo=datos.ramo,
        producto=datos.producto,
        concepto=datos.concepto,
        cliente=datos.cliente,
    )
    # Solo para mostrarlo en la vista previa; el flujo vuelve a leerlo del PDF.
    registro.ruc = datos.ruc
    return registro


def registros_pacifico_desde_pdfs(pdf_paths: list[Path], nombres: list[str] | None = None) -> AvisosDesdePdf:
    resultado = AvisosDesdePdf()
    vistos: set[str] = set()
    nombres = nombres or [p.name for p in pdf_paths]

    for pdf_path, nombre in zip(pdf_paths, nombres):
        try:
            registro = _registro_pacifico(pdf_path)
        except Exception as error:
            logger.warning("No se pudo leer {} como aviso Pacífico: {}", nombre, error)
            resultado.advertencias.append(
                f"{nombre}: no se reconoció como aviso/factura Pacífico; no se cargará."
            )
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
            "PDF {} -> aviso {} | póliza {} | prima {} | fecha pago {}",
            nombre,
            registro.aviso_original,
            registro.poliza_certf,
            registro.prima_neta,
            registro.fecha_pago,
        )

    return resultado
