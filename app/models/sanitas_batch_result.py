from dataclasses import dataclass, field

from app.models.sanitas_single_result import SanitasSingleResult


@dataclass
class SanitasBatchResult:
    total_detectados: int
    total_con_pdf: int = 0

    exitosos: list[SanitasSingleResult] = field(default_factory=list)
    pendientes_cliente: list[SanitasSingleResult] = field(default_factory=list)
    fallidos: list[SanitasSingleResult] = field(default_factory=list)

    @property
    def success_count(self) -> int:
        return len(self.exitosos)

    @property
    def pendientes_cliente_count(self) -> int:
        return len(self.pendientes_cliente)

    @property
    def fallidos_count(self) -> int:
        return len(self.fallidos)
