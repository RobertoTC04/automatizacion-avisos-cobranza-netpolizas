"""Entrada "PDF de avisos" de Protecta: registros armados solo con los PDFs.

Se usa cuando todavía no hay liquidación de comisiones y hay que subir los
avisos de cobranza SCTR (AC-SCTR-...) igual. Mismas reglas que en Sanitas:
- Fecha de pago = fecha de emisión de cada PDF.
- Sin datos de comisión. Al crear una póliza no se escribe el %; se deja el
  que NetPolizas pone al elegir ramo y producto.
"""

from pathlib import Path

from app.core.logger import logger
from app.extractors.protecta_pdf_extractor import extraer_datos_pdf_protecta
from app.extractors.sanitas_avisos_pdf import AvisosDesdePdf
from app.models.protecta import ProtectaRecord


def _registro_protecta(pdf_path: Path) -> ProtectaRecord:
    datos = extraer_datos_pdf_protecta(pdf_path)
    faltantes = [
        nombre
        for nombre, valor in (("cliente/RUC", datos.ruc), ("prima comercial", datos.prima_neta))
        if not valor
    ]
    if faltantes:
        raise ValueError("faltan datos en el PDF: " + ", ".join(faltantes))

    registro = ProtectaRecord(
        aviso_original=datos.aviso_original,
        aviso_limpio=datos.aviso_limpio,
        documento_legal="",
        ruc=datos.ruc,
        cliente=datos.cliente or "",
        prima_neta=float(datos.prima_neta),
        comision=None,
        fecha_pago=datos.fecha_emision,
        tipo_documento="AVISO DE COBRANZA",
    )
    # Solo para mostrarla en la vista previa; el flujo usa la póliza del PDF.
    registro.poliza_certf = datos.poliza_certf
    return registro


def registros_protecta_desde_pdfs(pdf_paths: list[Path], nombres: list[str] | None = None) -> AvisosDesdePdf:
    resultado = AvisosDesdePdf()
    vistos: set[str] = set()
    nombres = nombres or [p.name for p in pdf_paths]

    for pdf_path, nombre in zip(pdf_paths, nombres):
        try:
            registro = _registro_protecta(pdf_path)
        except Exception as error:
            logger.warning("No se pudo leer {} como aviso Protecta: {}", nombre, error)
            resultado.advertencias.append(
                f"{nombre}: no se reconoció como aviso de cobranza Protecta SCTR; no se cargará."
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
