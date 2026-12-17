"""Registro Protecta Vida Ley Trabajadores.

Sale de la liquidación de comisiones (TXT): póliza, contratante, fecha,
factura F014 (aviso), prima con IGV, % y comisión sin IGV.
El RUC, la vigencia y la emisión salen del PDF de la póliza que se sube
antes de ejecutar.
"""

from dataclasses import dataclass

from app.models.protecta import ProtectaRecord


RAMO_PROTECTA_VIDA_LEY = "VIDA - LEY"
PRODUCTO_PROTECTA_VIDA_LEY = "EMPLEADOS / OBREROS"


@dataclass
class ProtectaVidaLeyRecord(ProtectaRecord):
    poliza_certf: str = ""
    prima_total: float = 0.0


def es_registro_protecta_vida_ley(registro) -> bool:
    return isinstance(registro, ProtectaVidaLeyRecord)
