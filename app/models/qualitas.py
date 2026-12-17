"""Registros Quálitas (seguros vehiculares).

De la liquidación de comisiones salen: póliza, recibo (= aviso de cobranza),
cuota, fecha de pago, asegurado, prima neta, % y comisión.
De la boleta o factura del recibo (PDF que se sube antes de ejecutar) salen:
DNI/RUC del cliente, vigencia, emisión, moneda, tipo de seguro y vehículo.
"""

from dataclasses import dataclass

from app.models.protecta import ProtectaRecord
from app.models.protecta_pdf_data import ProtectaPdfData


COMPANIA_QUALITAS = "QUÁLITAS COMPAÑÍA DE SEGUROS S.A."
RAMO_QUALITAS = "VEHICULOS / AUTOMOVILES | VEHICULAR"

# "TIPO SEGURO" de la boleta -> Producto en NetPolizas.
PRODUCTOS_QUALITAS = {
    "AMPLIA": "AMPLIA TODO RIESGO",
}


@dataclass
class QualitasRecord(ProtectaRecord):
    poliza_certf: str = ""
    endoso: str = ""
    cuota: str = ""
    tipo_poliza: str = ""
    moneda: str = "US$"


@dataclass
class QualitasPdfData(ProtectaPdfData):
    compania: str = COMPANIA_QUALITAS
    ramo: str = RAMO_QUALITAS
    producto: str | None = None
    tipo_seguro: str | None = None
    descripcion: str | None = None
    comprobante: str | None = None


def producto_qualitas(tipo_seguro: str | None) -> str | None:
    """AMPLIA -> AMPLIA TODO RIESGO. Un tipo nuevo se usa tal cual para buscarlo en la lista."""
    if not tipo_seguro:
        return None
    tipo = " ".join(tipo_seguro.upper().split())
    return PRODUCTOS_QUALITAS.get(tipo, tipo)
