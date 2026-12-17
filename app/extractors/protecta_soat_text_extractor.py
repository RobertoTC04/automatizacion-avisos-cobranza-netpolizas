"""Lectura de la liquidación Protecta SOAT (TXT, imagen o PDF de liquidación).

Es el mismo "Detalle de Lote de Comisiones" de Vida Ley, con dos columnas más
(Nro. Planilla y Placa). Cada fila trae:
    Ramo | Nro. Planilla | Póliza | Placa | Contratante | Fecha Emisión |
    Estado | Nro Factura | Prima | % Comisión | Comisión | IGV | Total

Se toman la póliza, la placa, el contratante, la fecha (fecha de pago), la
factura o boleta (B005-844556 -> aviso 844556), la prima (con IGV), el % y la
comisión sin IGV. La prima neta se calcula: prima ÷ 1,18.

Las filas "TOTAL MES ..." se ignoran. Las notas de crédito o filas negativas
no se cargan (se registran a mano): se avisa en la vista previa.
"""

import re

from app.core.logger import logger
from app.extractors.protecta_vida_ley_text_extractor import IGV, _fecha, _monto
from app.extractors.sanitas_eps_text_extractor import RegistrosConAvisos
from app.models.protecta_soat import TIPO_DOCUMENTO_SOAT, ProtectaSoatRecord


_NUM = r"-?\s*[\d.,]+"

_PATRON_FILA = re.compile(
    r"\bSOAT\s+"
    r"(?P<planilla>\d{4,10})\s+"
    r"(?P<poliza>\d{6,12})\s+"
    # Placa: 6 caracteres con al menos un número (F7U869, CZW539, BSD707).
    r"(?:(?P<placa>(?=[A-Z0-9-]*\d)[A-Z0-9]{2,4}-?[A-Z0-9]{2,4})\s+)?"
    r"(?P<cliente>.+?)\s+"
    r"(?P<fecha>\d{1,2}/\d{1,2}/\d{4})\s+"
    r"(?P<estado>[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ ]*?)\s+"
    r"(?P<factura>[BF][A-Z0-9]{2,3}\s*-\s*\d+)\s+"
    rf"S/\s*(?P<prima>{_NUM})\s+"
    r"(?P<porcentaje>[\d.,]+)\s+"
    rf"S/\s*(?P<comision>{_NUM})\s+"
    rf"S/\s*(?P<igv>{_NUM})\s+"
    rf"S/\s*(?P<total>{_NUM})",
    re.IGNORECASE,
)


def extraer_registros_protecta_soat(texto: str) -> RegistrosConAvisos:
    resultado = RegistrosConAvisos()
    plano = " ".join(texto.split())
    vistos: set[str] = set()

    for match in _PATRON_FILA.finditer(plano):
        factura = re.sub(r"\s+", "", match.group("factura")).upper()
        aviso_limpio = factura.split("-", 1)[1]
        cliente = " ".join(match.group("cliente").split())
        prima_total = _monto(match.group("prima"))
        monto_comision = _monto(match.group("comision"))

        # Las notas de crédito SOAT (BC/FC o importes negativos) se registran a mano.
        if factura[:2] in {"BC", "FC"} or prima_total < 0 or monto_comision < 0:
            aviso = (
                f"SOAT: {factura} de {cliente} (póliza {match.group('poliza')}) es una nota de "
                "crédito o un importe negativo; no se carga, regístrala a mano."
            )
            logger.warning(aviso)
            resultado.advertencias.append(aviso)
            continue

        if aviso_limpio in vistos:
            logger.warning("Factura SOAT repetida en el texto, se usa una sola vez: {}", factura)
            continue
        vistos.add(aviso_limpio)

        resultado.append(
            ProtectaSoatRecord(
                aviso_original=factura,
                aviso_limpio=aviso_limpio,
                documento_legal="",
                ruc="",
                cliente=cliente,
                prima_neta=round(prima_total / IGV, 2),
                comision=_monto(match.group("porcentaje")),
                fecha_pago=_fecha(match.group("fecha")),
                tipo_documento=TIPO_DOCUMENTO_SOAT,
                monto_comision=monto_comision,
                poliza_certf=match.group("poliza"),
                prima_total=prima_total,
                placa=(match.group("placa") or "").upper(),
                planilla=match.group("planilla"),
            )
        )

    if resultado:
        logger.success(f"Registros Protecta SOAT extraídos desde texto: {len(resultado)}")
    return resultado
