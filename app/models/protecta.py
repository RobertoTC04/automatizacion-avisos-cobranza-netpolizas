from dataclasses import dataclass


@dataclass
class ProtectaRecord:
    aviso_original: str
    aviso_limpio: str
    documento_legal: str
    ruc: str
    cliente: str
    prima_neta: float
    comision: float
    fecha_pago: str
    tipo_documento: str | None = None
    monto_comision: float | None = None
    es_nota_credito: bool = False
    aviso_relacionado: str | None = None
