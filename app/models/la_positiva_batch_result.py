from dataclasses import dataclass, field

from app.models.la_positiva_single_result import LaPositivaSingleResult


@dataclass
class LaPositivaBatchResult:
    total_detectados: int
    total_con_pdf: int = 0
    exitosos: list[LaPositivaSingleResult] = field(default_factory=list)
    pendientes_cliente: list[LaPositivaSingleResult] = field(default_factory=list)
    fallidos: list[LaPositivaSingleResult] = field(default_factory=list)
