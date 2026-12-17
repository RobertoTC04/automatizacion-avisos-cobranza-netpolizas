"""Lectura del PDF de la póliza Quálitas (Póliza de Seguro Vehicular).

Se sube junto al PDF del aviso. De la hoja "DESCRIPCIÓN DEL VEHÍCULO ASEGURADO"
(normalmente la página 3) salen los datos para la Materia Asegurada (Extracto):

    10001 MARCA MODELO-X STD. MAS 2.0 T Y HASTA 7.5 T
    Placas: ABC123   Año: 2023   Color: BLANCO
    Chasis: XXXDEMO0000000007   Motor: MT00000007
    Uso: CARGA

El Chasis es la "Serie" del formulario de NetPolizas.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from app.core.pdf_text_cache import extract_pdf_text


@dataclass
class QualitasPolizaPdf:
    poliza_certf: str
    certificado: str | None = None
    placa: str | None = None
    marca: str | None = None
    modelo: str | None = None
    descripcion: str | None = None
    anio: str | None = None
    color: str | None = None
    serie: str | None = None  # Chasis
    motor: str | None = None
    uso: str | None = None
    prima_neta: float | None = None


def es_pdf_poliza_qualitas(texto: str) -> bool:
    """La póliza trae la descripción del vehículo; la boleta/factura no."""
    normal = " ".join(str(texto or "").upper().split())
    return "SEGURO VEHICULAR" in normal and re.search(r"DESCRIPCI.N\s+DEL\s+VEH.CULO", normal) is not None


def _buscar(patron: str, texto: str) -> str | None:
    match = re.search(patron, texto, re.IGNORECASE)
    return " ".join(match.group(1).split()) if match else None


def extraer_poliza_qualitas(pdf_path: str | Path) -> QualitasPolizaPdf:
    pdf_path = Path(pdf_path)
    texto = extract_pdf_text(pdf_path, mode="layout")
    if not es_pdf_poliza_qualitas(texto):
        raise ValueError(f"{pdf_path.name} no es una póliza vehicular Quálitas.")

    cabecera = re.search(
        r"P.LIZA\s+ENDOSO\s+CERTIFICADO\s+(\d{8,12})\s+(\d{1,6})\s+(\d{1,6})", texto, re.IGNORECASE
    )
    if not cabecera:
        raise ValueError(f"{pdf_path.name}: no se encontró el número de póliza.")

    descripcion = _buscar(r"DESCRIPCI.N\s+DEL\s+VEH.CULO\s+ASEGURADO\s*\n\s*([^\n]+)", texto)
    marca = modelo = None
    if descripcion:
        # "10001MARCA MODELO-X ..." (código pegado a la marca).
        partes = re.match(r"\d*\s*([A-ZÁÉÍÓÚÑ&.-]+)\s+(\S+)", descripcion)
        if partes:
            marca, modelo = partes.group(1), partes.group(2)
        descripcion = re.sub(r"^\d+\s*", "", descripcion)

    prima = _buscar(r"Prima\s+Neta\*?\s*(?:US|S/)?\$?\s*(\d[\d,]*\.\d{2})", texto)

    return QualitasPolizaPdf(
        poliza_certf=cabecera.group(1),
        certificado=cabecera.group(3),
        placa=_buscar(r"Placas?\s*:\s*([A-Z0-9-]+)", texto),
        marca=marca,
        modelo=modelo,
        descripcion=descripcion,
        anio=_buscar(r"A.o\s*:\s*(\d{4})", texto),
        color=_buscar(r"Color\s*:\s*([A-ZÁÉÍÓÚÑ ]+?)(?:\s{2,}|\n|$)", texto),
        serie=_buscar(r"Chasis\s*:\s*([A-Z0-9-]+)", texto),
        motor=_buscar(r"Motor\s*:\s*([A-Z0-9-]+)", texto),
        uso=_buscar(r"Uso\s*:\s*([A-ZÁÉÍÓÚÑ ]+?)(?:\s{2,}|\n|$)", texto),
        prima_neta=float(prima.replace(",", "")) if prima else None,
    )
