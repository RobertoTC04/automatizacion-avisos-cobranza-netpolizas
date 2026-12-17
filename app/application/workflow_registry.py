from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.workflows.pacifico_batch_workflow import PacificoBatchWorkflow
from app.workflows.protecta_planes_workflow import ProtectaPlanesWorkflow
from app.workflows.rimac_batch_workflow import RimacBatchWorkflow
from app.workflows.sanitas_planes_workflow import SanitasPlanesWorkflow
from app.workflows.mapfre_batch_workflow import MapfreBatchWorkflow
from app.workflows.la_positiva_batch_workflow import LaPositivaBatchWorkflow
from app.workflows.qualitas_batch_workflow import QualitasBatchWorkflow


WorkflowFactory = Callable[[bool], Any]


class WorkflowRegistry:
    """Registro central de workflows reales por compañía."""

    def __init__(self) -> None:
        self._factories: dict[str, WorkflowFactory] = {
            # SCTR sigue su flujo de siempre; Vida Ley Trabajadores va a su
            # propio flujo.
            "protecta": lambda permitir: ProtectaPlanesWorkflow(
                permitir_crear_poliza=permitir
            ),
            # SCTR Salud sigue su flujo de siempre; Potestativo Familiar y
            # Plan Regular van a su propio flujo.
            "sanitas": lambda permitir: SanitasPlanesWorkflow(
                permitir_crear_poliza=permitir
            ),
            "pacifico": lambda permitir: PacificoBatchWorkflow(
                permitir_crear_poliza=permitir
            ),
            "rimac": lambda permitir: RimacBatchWorkflow(
                permitir_crear_poliza=permitir
            ),
            "mapfre": lambda permitir: MapfreBatchWorkflow(
                permitir_crear_poliza=permitir
            ),
            "la_positiva": lambda permitir: LaPositivaBatchWorkflow(
                permitir_crear_poliza=permitir
            ),
            # Boletas/facturas de los recibos subidas por el usuario (no Gmail).
            "qualitas": lambda permitir: QualitasBatchWorkflow(
                permitir_crear_poliza=permitir
            ),
        }

    def register(self, company: str, factory: WorkflowFactory) -> None:
        self._factories[company.strip().lower()] = factory

    def create(self, company: str, permitir_crear_poliza: bool) -> Any:
        key = company.strip().lower()
        try:
            return self._factories[key](permitir_crear_poliza)
        except KeyError as exc:
            raise ValueError(f"Compañía no soportada: {company}") from exc
