from dataclasses import dataclass


COMPANIA_RIMAC_SEGUROS = "RIMAC SEGUROS Y REASEGUROS"
COMPANIA_RIMAC_EPS = "RIMAC EPS"


@dataclass
class RimacRecord:
    """
    Registro leído desde TXT/OCR de Rímac.

    Importante:
    - compañía, ramo y producto NO van al Excel de Trama Primas.
    - Solo sirven para crear póliza si NetPolizas no encuentra la póliza.
    - El Excel universal usa póliza, aviso, fechas, prima y fecha de pago.
    """

    aviso_original: str
    aviso_limpio: str
    poliza_certf: str
    fecha_pago: str
    prima_neta: float
    comision: float
    compania: str = COMPANIA_RIMAC_SEGUROS
    producto_txt: str | None = None
    ramo: str | None = None
    producto: str | None = None
    cliente: str | None = None
    documento_legal: str | None = None
    tipo: str | None = None
    monto_comision: float | None = None

    @property
    def gmail_query(self) -> str:
        """Rímac se busca por aviso de cobranza limpio."""
        return self.aviso_limpio

    @property
    def pdf_filename(self) -> str:
        """Nombre local recomendado para el PDF correcto."""
        return f"{self.poliza_certf}_{self.aviso_limpio}.pdf"
