from dataclasses import dataclass, field

from app.models.rimac_single_result import RimacSingleResult


@dataclass
class RimacBatchResult:
    total_detectados: int
    total_con_pdf: int = 0
    exitosos: list[RimacSingleResult] = field(default_factory=list)
    pendientes_cliente: list[RimacSingleResult] = field(default_factory=list)
    fallidos: list[RimacSingleResult] = field(default_factory=list)

    @property
    def success_count(self) -> int:
        return len(self.exitosos)

    @property
    def pendientes_cliente_count(self) -> int:
        return len(self.pendientes_cliente)

    @property
    def fallidos_count(self) -> int:
        return len(self.fallidos)
