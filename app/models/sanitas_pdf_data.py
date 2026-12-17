from dataclasses import dataclass


@dataclass
class SanitasPdfData:
    aviso_original: str
    aviso_limpio: str
    poliza_certf: str
    fecha_emision: str
    vigencia_inicio: str
    vigencia_fin: str
    compania: str = "SANITAS EPS"
    ramo: str = "SCTR"
    producto: str = "SALUD"
    concepto: str | None = None
    cliente: str | None = None
    ruc: str | None = None
    moneda: str | None = None
    prima_neta: float | None = None
    igv: float | None = None
    prima_total: float | None = None
