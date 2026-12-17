"""Entrada "PDF de avisos" de Rímac: registros armados solo con los PDFs.

Sirve cuando todavía no llega la liquidación de comisiones. Mismas reglas que
en Sanitas, Protecta y Quálitas:
- Fecha de pago = fecha de emisión del PDF.
- Prima neta = valor sin IGV del PDF.
- Sin datos de comisión: al crear una póliza no se escribe el %; se deja el
  que NetPolizas pone. El % y el importe se corrigen cuando llegue la liquidación.
- Póliza sin ceros adelante (0000071167 -> 71167) y aviso sin prefijo
  (CC-7734244650 -> 7734244650).
"""

from pathlib import Path

from app.core.logger import logger
from app.extractors.rimac_pdf_extractor import extraer_datos_pdf_rimac
from app.extractors.sanitas_avisos_pdf import AvisosDesdePdf
from app.models.rimac import RimacRecord


def _registro_rimac(pdf_path: Path) -> RimacRecord:
    datos = extraer_datos_pdf_rimac(pdf_path)
    faltantes = [
        nombre
        for nombre, valor in (
            ("DNI/RUC o nombre del cliente", datos.ruc or datos.cliente),
            ("prima", datos.prima_neta),
            ("fecha de emisión", datos.fecha_emision),
        )
        if not valor
    ]
    if faltantes:
        raise ValueError("faltan datos en el PDF: " + ", ".join(faltantes))

    registro = RimacRecord(
        aviso_original=datos.aviso_original,
        aviso_limpio=datos.aviso_limpio,
        poliza_certf=datos.poliza_certf,
        fecha_pago=datos.fecha_emision,
        prima_neta=float(datos.prima_neta),
        comision=None,
        compania=datos.compania,
        producto_txt=datos.concepto,
        ramo=datos.ramo,
        producto=datos.producto,
        cliente=datos.cliente,
        tipo="PDF DE AVISO",
    )
    # Solo para mostrarlo en la vista previa; el flujo vuelve a leerlo del PDF.
    registro.ruc = datos.ruc
    return registro


def registros_rimac_desde_pdfs(pdf_paths: list[Path], nombres: list[str] | None = None) -> AvisosDesdePdf:
    resultado = AvisosDesdePdf()
    vistos: set[str] = set()
    nombres = nombres or [p.name for p in pdf_paths]

    for pdf_path, nombre in zip(pdf_paths, nombres):
        try:
            registro = _registro_rimac(pdf_path)
        except Exception as error:
            logger.warning("No se pudo leer {} como aviso Rímac: {}", nombre, error)
            resultado.advertencias.append(
                f"{nombre}: no se reconoció como aviso/boleta Rímac; no se cargará."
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
