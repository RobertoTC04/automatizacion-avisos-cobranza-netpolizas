from __future__ import annotations

from dataclasses import dataclass


@dataclass
class MapfrePdfData:
    aviso_original: str
    aviso_limpio: str
    poliza_certf: str

    fecha_emision: str | None = None
    vigencia_inicio: str | None = None
    vigencia_fin: str | None = None

    compania: str | None = None
    cliente: str | None = None
    ruc: str | None = None

    ramo: str | None = None
    producto: str | None = None
    titulo: str | None = None

    prima_neta: float | None = None
    prima_total: float | None = None
    moneda: str | None = None

    @property
    def pdf_filename(self) -> str:
        return f"{self.poliza_certf}_{self.aviso_limpio}.pdf"
