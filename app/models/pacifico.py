from dataclasses import dataclass
from typing import Optional


COMPANIA_PACIFICO_SEGUROS = "PACÍFICO COMPAÑÍA DE SEGUROS Y REASEGUROS"
COMPANIA_PACIFICO_EPS = "PACIFICO EPS"
RUC_PACIFICO_SEGUROS = "20332970411"
RUC_PACIFICO_EPS = "20431115825"


@dataclass
class PacificoRecord:
    """
    Registro leído desde el TXT/OCR de liquidación/comisiones de Pacífico.

    Importante:
    - compania, ramo y producto NO se escriben en la Trama Primas.
    - Esos campos solo se usan si NetPolizas no encuentra la póliza y toca crearla.
    - El Excel universal usa: poliza_certf, aviso_limpio, fechas y prima.
    """

    aviso_original: str
    aviso_limpio: str
    poliza_certf: str
    fecha_pago: str
    prima_neta: float
    comision: float
    compania: str
    compania_ruc: str | None = None
    ramo: str | None = None
    producto: str | None = None
    prod: str | None = None
    ram: str | None = None
    documento_legal: str | None = None
    concepto: str | None = None
    cliente: str | None = None
    monto_comision: float | None = None
    it: str | None = None
    fecha_movimiento: str | None = None
    tipo_movimiento: str | None = None

    @property
    def gmail_query(self) -> str:
        """
        Para Pacífico, el correo se busca por el aviso limpio.
        Luego se revisan los PDFs adjuntos por contenido porque puede haber
        varios correos y varios PDFs en cada correo.
        """
        return self.aviso_limpio

    @property
    def pdf_filename(self) -> str:
        """
        Nombre local recomendado para el PDF correcto.
        Ejemplo: poliza=789 y aviso=123 -> 789_123.pdf
        """
        return f"{self.poliza_certf}_{self.aviso_limpio}.pdf"
