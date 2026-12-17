from __future__ import annotations

from typing import Any
from time import perf_counter

from app.core.logger import logger

from .execution_models import ExecutionSummary
from .file_retention_service import FileRetentionService
from .history_service import ExcelHistoryService
from .result_formatter import ResultFormatter
from .workflow_registry import WorkflowRegistry


class AutomationService:
    """Caso de uso oficial para ejecutar la automatización completa."""

    def __init__(
        self,
        workflows: WorkflowRegistry | None = None,
        formatter: ResultFormatter | None = None,
        retention: FileRetentionService | None = None,
        history: ExcelHistoryService | None = None,
    ) -> None:
        self.workflows = workflows or WorkflowRegistry()
        self.formatter = formatter or ResultFormatter()
        self.retention = retention or FileRetentionService(retention_days=2)
        self.history = history or ExcelHistoryService()

    def startup_cleanup(self) -> list[str]:
        deleted = [str(path) for path in self.retention.cleanup()]
        self.history.prune_missing()
        return deleted

    def execute(
        self,
        *,
        company: str,
        records: list[Any],
        permitir_crear_poliza: bool,
    ) -> ExecutionSummary:
        started = perf_counter()
        workflow = self.workflows.create(company, permitir_crear_poliza)
        raw_result = workflow.run(records)
        summary = self.formatter.format(company, raw_result, records)
        self.history.register(company, summary.excel_files)
        elapsed = perf_counter() - started
        logger.info(
            "Rendimiento workflow {}: {:.2f}s total | {} registro(s)",
            company,
            elapsed,
            len(records),
        )
        return summary
