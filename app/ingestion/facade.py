from __future__ import annotations

from pathlib import Path
from typing import Any

from .input_source import Company, InputType
from .models import IngestionResult
from .service import IngestionService


class InputFacade:
    """Contrato único para CLI, frontend y futuros workflows.

    El frontend solo envía compañía + fuente. La fachada devuelve los mismos
    modelos que ya consumen los workflows existentes, sin duplicarlos.
    """

    def __init__(self, service: IngestionService | None = None) -> None:
        self.service = service or IngestionService()

    def process_text(
        self,
        company: Company | str,
        text: str,
    ) -> IngestionResult:
        return self.service.process(
            company=company,
            input_type=InputType.TXT,
            text=text,
        )

    def process_file(
        self,
        company: Company | str,
        file_path: str | Path,
        *,
        save_generated_text: bool = True,
    ) -> IngestionResult:
        return self.service.process(
            company=company,
            input_type=None,
            file_path=file_path,
            save_generated_text=save_generated_text,
        )

    @staticmethod
    def preview(result: IngestionResult) -> dict[str, Any]:
        records: list[dict[str, Any]] = []
        for record in result.records:
            if hasattr(record, "model_dump"):
                records.append(record.model_dump())
            elif hasattr(record, "__dict__"):
                records.append(dict(record.__dict__))
            else:
                records.append({"value": str(record)})

        return {
            "company": result.company.value,
            "input_type": result.input_type.value,
            "records_count": result.records_count,
            "records": records,
            "warnings": list(result.warnings),
            "generated_text_path": (
                str(result.generated_text_path)
                if result.generated_text_path is not None
                else None
            ),
        }
