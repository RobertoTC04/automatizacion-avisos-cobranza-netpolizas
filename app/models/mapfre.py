from __future__ import annotations

from dataclasses import dataclass


MAPFRE_COMPANIES = ("MAPFRE EPS", "MAPFRE PERU", "MAPFRE VIDA")


@dataclass
class MapfreRecord:
    aviso_original: str
    aviso_limpio: str
    poliza_certf: str
    fecha_pago: str
    prima_neta: float
    comision: float
    compania: str
    cliente: str | None = None
    numero_referido: str | None = None
    nombre_ramo: str | None = None
    estado_recibo: str | None = None
    monto_comision: float | None = None
    moneda: str | None = None
    ramo: str | None = None
    producto: str | None = None
    documento_legal: str | None = None
    # Suma de "Importe Comisión" de toda la liquidación (antes de IGV).
    importe_liquidacion: float | None = None

    @property
    def gmail_query(self) -> str:
        return self.aviso_limpio

    @property
    def pdf_filename(self) -> str:
        return f"{self.poliza_certf}_{self.aviso_limpio}.pdf"
