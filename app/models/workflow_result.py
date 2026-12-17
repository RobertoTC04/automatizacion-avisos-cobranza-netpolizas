from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class WorkflowResult:
    success: bool
    message: str
    aviso: Optional[str] = None
    pdf_path: Optional[Path] = None
    error: Optional[str] = None