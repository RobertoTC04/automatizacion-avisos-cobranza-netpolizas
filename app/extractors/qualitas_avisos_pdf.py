"""Entrada "PDF de avisos" de Quálitas: registros armados solo con las boletas.

Sirve cuando todavía no llega la liquidación de comisiones y hay que registrar
los recibos igual. Mismas reglas que en Sanitas y Protecta:
- Fecha de pago = fecha de emisión de la boleta.
- Prima neta = valor sin IGV de la boleta (la cuota que se cobró).
- Sin datos de comisión: al crear una póliza no se escribe el %; se deja el
  que NetPolizas pone. El % y el importe se corrigen cuando llegue la liquidación.
"""

from pathlib import Path

from app.core.logger import logger
from app.core.pdf_text_cache import extract_pdf_text
from app.extractors.qualitas_poliza_pdf_extractor import es_pdf_poliza_qualitas
from app.extractors.qualitas_pdf_extractor import extraer_datos_pdf_qualitas
from app.extractors.sanitas_avisos_pdf import AvisosDesdePdf
from app.models.qualitas import QualitasRecord


def _registro_qualitas(pdf_path: Path) -> QualitasRecord:
    datos = extraer_datos_pdf_qualitas(pdf_path)
    faltantes = [
        nombre
        for nombre, valor in (("DNI/RUC del cliente", datos.ruc), ("valor de venta", datos.prima_neta))
        if not valor
    ]
    if faltantes:
        raise ValueError("faltan datos en el PDF: " + ", ".join(faltantes))

    return QualitasRecord(
        aviso_original=datos.aviso_original,
        aviso_limpio=datos.aviso_limpio,
        documento_legal=datos.comprobante or "",
        ruc=datos.ruc,
        cliente=datos.cliente or "",
        prima_neta=float(datos.prima_neta),
        comision=None,
        fecha_pago=datos.fecha_emision,
        tipo_documento="BOLETA / FACTURA",
        poliza_certf=datos.poliza_certf,
        moneda=datos.moneda or "US$",
    )


def registros_qualitas_desde_pdfs(pdf_paths: list[Path], nombres: list[str] | None = None) -> AvisosDesdePdf:
    resultado = AvisosDesdePdf()
    vistos: set[str] = set()
    nombres = nombres or [p.name for p in pdf_paths]

    for pdf_path, nombre in zip(pdf_paths, nombres):
        # PDF de la póliza: no es un aviso; se guarda para subirlo y leer la placa al ejecutar.
        try:
            if es_pdf_poliza_qualitas(extract_pdf_text(pdf_path, mode="plain")):
                resultado.pdf_paths.append(pdf_path)
                logger.info("PDF {}: póliza Quálitas (se sube junto a su aviso).", nombre)
                continue
        except Exception:
            pass
        try:
            registro = _registro_qualitas(pdf_path)
        except Exception as error:
            logger.warning("No se pudo leer {} como boleta Quálitas: {}", nombre, error)
            resultado.advertencias.append(
                f"{nombre}: no se reconoció como boleta/factura de un recibo Quálitas; no se cargará."
            )
            continue

        if registro.aviso_limpio in vistos:
            resultado.advertencias.append(
                f"{nombre}: el recibo {registro.aviso_original} ya estaba en otro PDF; se usa una sola vez."
            )
            continue

        vistos.add(registro.aviso_limpio)
        resultado.registros.append(registro)
        resultado.pdf_paths.append(pdf_path)
        logger.info(
            "PDF {} -> recibo {} | póliza {} | prima {} | fecha pago {}",
            nombre,
            registro.aviso_original,
            registro.poliza_certf,
            registro.prima_neta,
            registro.fecha_pago,
        )

    return resultado
