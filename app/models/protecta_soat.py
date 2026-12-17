"""Registro Protecta SOAT.

Sale de la liquidación de comisiones ("Detalle de Lote de Comisiones"):
planilla, póliza, placa, contratante, fecha, factura/boleta B005/F005
(el número sin la serie es el aviso), prima con IGV, % y comisión sin IGV.
El DNI/RUC, la vigencia y la emisión salen de la boleta/factura (PDF) que se
descarga de la plataforma y se sube antes de ejecutar.
"""

from dataclasses import dataclass

from app.models.protecta import ProtectaRecord


RAMO_PROTECTA_SOAT = "SOAT"
PRODUCTO_PROTECTA_SOAT = "SOAT"
TIPO_DOCUMENTO_SOAT = "SOAT"


@dataclass
class ProtectaSoatRecord(ProtectaRecord):
    poliza_certf: str = ""
    prima_total: float = 0.0
    placa: str = ""
    planilla: str = ""


def es_registro_protecta_soat(registro) -> bool:
    return isinstance(registro, ProtectaSoatRecord)
