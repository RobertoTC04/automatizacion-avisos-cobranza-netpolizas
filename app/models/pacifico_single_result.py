from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class PacificoSingleResult:
    success: bool
    status: str
    message: str

    aviso_original: str
    aviso_limpio: str
    cliente: str | None
    documento: str | None

    poliza_certf: Optional[str] = None
    pdf_path: Optional[Path] = None
    excel_path: Optional[Path] = None

    cliente_existe: Optional[bool] = None
    poliza_existe: Optional[bool] = None
    poliza_creada: bool = False
    pdf_subido: bool = False
    pdf_duplicado: bool = False

    compania: Optional[str] = None
    ramo: Optional[str] = None
    producto: Optional[str] = None

    error: Optional[str] = None
