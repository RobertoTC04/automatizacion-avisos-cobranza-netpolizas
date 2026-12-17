"""Registro Sanitas de los planes EPS: Potestativo Familiar y Plan Regular.

Se separa de SCTR Salud (SanitasRecord) para no cambiar su comportamiento.
Hereda de SanitasRecord porque la trama, la revisión en NetPolizas y la
búsqueda en Gmail usan los mismos datos básicos (aviso, prima, fecha de pago).
"""

from dataclasses import dataclass

from app.models.sanitas import SanitasRecord


# Ramo y producto con los que cada plan se registra en NetPolizas.
PLANES_SANITAS_EPS = {
    "POTESTATIVO FAMILIAR": ("EPS", "EPS"),
    "PLAN REGULAR": ("SALUD", "PLAN REGULAR"),
}

# Prefijo de la "Referencia de pago" (aviso de cobranza). Se busca solo con los números.
PREFIJO_AVISO_SANITAS_EPS = "EPS"

# Devoluciones (notas de crédito) que se cargan solas: (plan, tipo de documento).
# Su aviso es la factura que devuelven ("F002-04155019" -> 04155019) y su PDF sí se sube.
# Otras devoluciones (por ejemplo de Potestativo Familiar) se avisan para cargarlas a mano.
DEVOLUCIONES_SANITAS_EPS = {("PLAN REGULAR", "NCB")}


@dataclass
class SanitasEpsRecord(SanitasRecord):
    plan: str | None = None
    poliza_certf: str | None = None  # Contrato
    vigencia_inicio: str | None = None
    vigencia_fin: str | None = None
    # Letras del aviso: "EPS" en boletas/facturas, "F002" en una devolución.
    prefijo_aviso: str = PREFIJO_AVISO_SANITAS_EPS
