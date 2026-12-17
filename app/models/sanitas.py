from dataclasses import dataclass


@dataclass
class SanitasRecord:
    aviso_original: str
    aviso_limpio: str
    documento_legal: str
    ruc: str
    cliente: str
    prima_neta: float
    comision: float
    fecha_pago: str
    compania: str = "SANITAS EPS"
    ramo: str = "SCTR"
    producto: str | None = None
    tipo_documento: str | None = None
    monto_comision: float | None = None
    es_nota_credito: bool = False
    aviso_relacionado: str | None = None

    @property
    def gmail_query(self) -> str:
        """Usa la referencia limpia; no decide la compañía por el prefijo."""
        return self.aviso_limpio
