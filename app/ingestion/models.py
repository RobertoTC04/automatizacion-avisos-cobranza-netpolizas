from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .input_source import Company, InputType


@dataclass(slots=True)
class IngestionResult:
    company: Company
    input_type: InputType
    raw_text: str
    clean_text: str
    records: list[Any] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_path: Path | None = None
    generated_text_path: Path | None = None

    @property
    def records_count(self) -> int:
        return len(self.records)

    @property
    def is_ready(self) -> bool:
        return bool(self.clean_text.strip()) and bool(self.records)
