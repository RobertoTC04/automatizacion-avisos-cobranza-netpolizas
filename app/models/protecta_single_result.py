from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class ProtectaSingleResult:
    success: bool
    status: str
    message: str

    aviso_original: str
    aviso_limpio: str
    cliente: str
    documento: str
    documento_legal: Optional[str] = None
    es_nota_credito: bool = False

    poliza_certf: Optional[str] = None
    pdf_path: Optional[Path] = None
    excel_path: Optional[Path] = None

    cliente_existe: Optional[bool] = None
    poliza_existe: Optional[bool] = None
    poliza_creada: bool = False
    pdf_subido: bool = False
    pdf_duplicado: bool = False

    error: Optional[str] = None