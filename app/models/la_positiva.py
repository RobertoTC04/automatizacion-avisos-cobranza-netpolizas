from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LaPositivaRecord:
    aviso_original: str
    aviso_limpio: str
    poliza_certf: str
    fecha_pago: str
    prima_neta: float
    comision: float
    ramo_txt: str
    cliente: str
    compania: str = "LA POSITIVA"
    monto_comision: float | None = None
    descuento: float | None = None
    avisos_fusionados: list[str] = field(default_factory=list)
    cantidad_fusionada: int = 1
    ramo: str | None = None
    producto: str | None = None
    moneda: str | None = None

    @property
    def gmail_query(self) -> str:
        return self.aviso_limpio

    @property
    def pdf_filename(self) -> str:
        return f"{self.poliza_certf}_{self.aviso_limpio}.pdf"
