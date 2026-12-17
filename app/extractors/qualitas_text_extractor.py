"""Lectura de la liquidación de comisiones Quálitas.

Cada fila de la tabla trae:
    Tipo Póliza | Póliza | Endoso | Recibo | Orden | Fecha Pago | Remesa |
    Asegurado y/o Concepto | Prima Neta | % Comisión | Importe Comisión |
    IGV | Cargo | Pago Comisión

    AUTO 0050979338 000000 0009645118 01/12 03/11/26 0007491825
    PEREZ CAMPOS MARCO ANTONIO 1,016.31 22.00 % 223.59 40.25 0.00 263.84

- Póliza: con sus ceros (0050979338), así está en NetPolizas.
- Aviso de cobranza: el número de Recibo (0009645118), con sus ceros.
- Prima neta: la de la liquidación (aunque la boleta sea de una sola cuota).
- Las filas con póliza 0000000000 (cargos, detracciones) no son avisos y se ignoran.
- Póliza normal con Recibo 0000000000: el recibo todavía no figura en la
  liquidación. El recibo real está en el PDF del aviso (boleta/factura) que se
  descarga de la plataforma de Quálitas; al ejecutar se une por la póliza y se
  toma de ahí. Mientras tanto la fila usa el aviso provisional PEND-<póliza>.
- Las filas con prima negativa son devoluciones: se registran igual (en la
  trama va el importe sin signo y TIPO_DOC = DEVOLUCION).
"""

import re

from app.core.logger import logger
from app.core.number_parser import parse_decimal_number
from app.extractors.sanitas_eps_text_extractor import RegistrosConAvisos
from app.models.qualitas import QualitasRecord


_MONTO = r"-?[\d,]+\.\d{2}"

_PATRON_FILA = re.compile(
    r"(?:\b(?P<tipo>[A-Z]{2,10})\s+)?"
    r"(?P<poliza>\d{8,12})\s+"
    r"(?P<endoso>\d{1,6})\s+"
    r"(?P<recibo>\d{8,12})\s+"
    r"(?P<orden>\d{2}\s*/\s*\d{2})\s+"
    # En el PDF la fecha y la remesa salen pegadas: "03/11/420007491825".
    r"(?P<fecha>\d{2}/\d{2}/(?:\d{4}(?=\s)|\d{2}))\s*"
    r"(?:(?P<remesa>\d{6,12})\s+)?"
    r"(?P<asegurado>.+?)\s+"
    rf"(?P<prima>{_MONTO})\s+"
    r"(?P<porcentaje>-?[\d.,]+)\s*%\s+"
    rf"(?P<importe>{_MONTO})\s+"
    rf"(?P<igv>{_MONTO})\s+"
    rf"(?P<cargo>{_MONTO})\s+"
    rf"(?P<pago>{_MONTO})"
)


PREFIJO_RECIBO_PENDIENTE = "PEND-"


def recibo_pendiente(registro) -> bool:
    """La fila venía con Recibo 0000000000 y aún no se sabe su recibo real."""
    return str(getattr(registro, "aviso_limpio", "") or "").startswith(PREFIJO_RECIBO_PENDIENTE)


def _fecha_completa(fecha: str) -> str:
    """03/11/26 -> 03/11/2026."""
    dia, mes, anio = fecha.split("/")
    if len(anio) == 2:
        anio = f"20{anio}"
    return f"{dia}/{mes}/{anio}"


def extraer_registros_qualitas_desde_texto(texto: str) -> RegistrosConAvisos:
    registros = RegistrosConAvisos()
    texto_unido = " ".join(str(texto or "").split())
    pendientes_por_poliza: dict[str, int] = {}

    for match in _PATRON_FILA.finditer(texto_unido):
        poliza = match.group("poliza")
        recibo = match.group("recibo")
        if not poliza.strip("0"):
            continue  # Cargo / detracción / pago: no es un aviso.
        if not recibo.strip("0"):
            # Recibo todavía no asignado: se toma del PDF del aviso al ejecutar.
            pendientes_por_poliza[poliza] = pendientes_por_poliza.get(poliza, 0) + 1
            numero = pendientes_por_poliza[poliza]
            recibo = f"{PREFIJO_RECIBO_PENDIENTE}{poliza}" + (f"-{numero}" if numero > 1 else "")
            registros.advertencias.append(
                f"Quálitas: la póliza {poliza} viene con Recibo 0000000000. Sube el PDF del aviso "
                "(boleta/factura) de esa póliza: de ahí se toma el recibo real."
            )

        prima_neta = parse_decimal_number(match.group("prima"))
        asegurado = " ".join(match.group("asegurado").split())
        if prima_neta < 0:
            # Devolución: se registra igual. En la trama va el importe sin signo
            # con TIPO_DOC = DEVOLUCION y NetPolizas lo muestra en negativo.
            logger.info(f"Quálitas: recibo {recibo} (póliza {poliza}) es devolución ({prima_neta:,.2f}).")

        registros.append(
            QualitasRecord(
                aviso_original=recibo,
                aviso_limpio=recibo,
                documento_legal="",
                ruc="",  # Sale de la boleta (DNI o RUC del cliente).
                cliente=asegurado,
                prima_neta=prima_neta,
                comision=parse_decimal_number(match.group("porcentaje")),
                fecha_pago=_fecha_completa(match.group("fecha")),
                tipo_documento=(match.group("tipo") or "").upper() or None,
                monto_comision=parse_decimal_number(match.group("importe")),
                poliza_certf=poliza,
                endoso=match.group("endoso"),
                cuota=match.group("orden").replace(" ", ""),
                tipo_poliza=(match.group("tipo") or "").upper(),
            )
        )

    logger.info("Quálitas: {} registro(s) leídos de la liquidación.", len(registros))
    return registros
