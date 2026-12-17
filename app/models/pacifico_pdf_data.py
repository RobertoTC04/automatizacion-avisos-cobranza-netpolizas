from dataclasses import dataclass


@dataclass
class PacificoPdfData:
    aviso_original: str
    aviso_limpio: str
    poliza_certf: str
    fecha_emision: str | None = None
    vigencia_inicio: str | None = None
    vigencia_fin: str | None = None
    compania: str | None = None
    ramo: str | None = None
    producto: str | None = None
    concepto: str | None = None
    cliente: str | None = None
    ruc: str | None = None
    moneda: str | None = None
    prima_neta: float | None = None
    prima_total: float | None = None
