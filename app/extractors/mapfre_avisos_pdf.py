"""Entrada "PDF de avisos" de MAPFRE: registros armados solo con los PDFs.

Sirve cuando todavía no llega la liquidación de comisiones. Mismas reglas que
en las otras compañías:
- Fecha de pago = fecha de emisión del PDF.
- Prima neta = Prima Comercial (sin IGV) del recibo.
- Sin datos de comisión: al crear una póliza no se escribe el %; se deja el
  que NetPolizas pone. El % y el importe se corrigen cuando llegue la liquidación.
- Vida Ley: la compañía (MAPFRE PERU / VIDA / EPS) no se adivina; al ejecutar se
  pregunta junto con el producto (empleados / obreros), como ya se hace.
"""

from pathlib import Path

from app.core.logger import logger
from app.core.pdf_text_cache import extract_pdf_text
from app.extractors.mapfre_pdf_extractor import (
    _extract_notice_candidates,
    extraer_datos_pdf_mapfre,
    extraer_texto_pdf_mapfre,
)
from app.extractors.sanitas_avisos_pdf import AvisosDesdePdf
from app.models.mapfre import MapfreRecord


def _aviso_del_pdf(pdf_path: Path) -> str:
    texto = extraer_texto_pdf_mapfre(pdf_path)
    try:
        texto += "\n" + extract_pdf_text(pdf_path, mode="layout")
    except Exception:
        pass
    candidatos = _extract_notice_candidates(texto)
    if len(candidatos) != 1:
        raise ValueError(
            "no se encontró el número de recibo" if not candidatos
            else f"hay varios números de recibo: {', '.join(sorted(candidatos))}"
        )
    return next(iter(candidatos))


def _registro_mapfre(pdf_path: Path) -> MapfreRecord:
    aviso = _aviso_del_pdf(pdf_path)
    datos = extraer_datos_pdf_mapfre(pdf_path, aviso_hint=aviso)
    faltantes = [
        nombre
        for nombre, valor in (
            ("DNI/RUC del cliente", datos.ruc),
            ("prima", datos.prima_neta),
            ("fecha de emisión", datos.fecha_emision),
        )
        if not valor
    ]
    if faltantes:
        raise ValueError("faltan datos en el PDF: " + ", ".join(faltantes))

    es_vida_ley = (datos.ramo or "").upper().startswith("VIDA - LEY")
    registro = MapfreRecord(
        aviso_original=datos.aviso_original,
        aviso_limpio=datos.aviso_limpio,
        poliza_certf=datos.poliza_certf,
        fecha_pago=datos.fecha_emision,
        prima_neta=float(datos.prima_neta),
        comision=None,
        # Vida Ley: vacía para que se elija al ejecutar (el PDF no la confirma).
        compania="" if es_vida_ley else (datos.compania or ""),
        cliente=datos.cliente,
        nombre_ramo=datos.titulo,
        moneda=datos.moneda,
        ramo=datos.ramo,
        producto=datos.producto,
    )
    # Solo para mostrarlo en la vista previa; el flujo vuelve a leerlo del PDF.
    registro.ruc = datos.ruc
    return registro


def registros_mapfre_desde_pdfs(pdf_paths: list[Path], nombres: list[str] | None = None) -> AvisosDesdePdf:
    resultado = AvisosDesdePdf()
    vistos: set[str] = set()
    nombres = nombres or [p.name for p in pdf_paths]

    for pdf_path, nombre in zip(pdf_paths, nombres):
        try:
            registro = _registro_mapfre(pdf_path)
        except Exception as error:
            logger.warning("No se pudo leer {} como recibo MAPFRE: {}", nombre, error)
            resultado.advertencias.append(
                f"{nombre}: no se reconoció como recibo/aviso MAPFRE; no se cargará."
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
