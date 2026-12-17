from dataclasses import dataclass


@dataclass
class ProtectaPdfData:
    aviso_original: str
    aviso_limpio: str
    poliza_certf: str
    fecha_emision: str
    vigencia_inicio: str
    vigencia_fin: str
    moneda: str | None = None
    prima_total: float | None = None
    # Opcionales: con liquidación salen del TXT; se usan en la entrada "PDF de avisos".
    cliente: str | None = None
    ruc: str | None = None
    prima_neta: float | None = None
