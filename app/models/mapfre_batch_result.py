from dataclasses import dataclass, field

from app.models.mapfre_single_result import MapfreSingleResult


@dataclass
class MapfreBatchResult:
    total_detectados: int
    total_con_pdf: int = 0
    exitosos: list[MapfreSingleResult] = field(default_factory=list)
    pendientes_cliente: list[MapfreSingleResult] = field(default_factory=list)
    fallidos: list[MapfreSingleResult] = field(default_factory=list)

    @property
    def success_count(self) -> int:
        return len(self.exitosos)

    @property
    def pendientes_cliente_count(self) -> int:
        return len(self.pendientes_cliente)

    @property
    def fallidos_count(self) -> int:
        return len(self.fallidos)
