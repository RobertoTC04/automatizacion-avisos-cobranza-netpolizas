"""Flujo Protecta SOAT.

Es el mismo flujo de Protecta Vida Ley, con estas diferencias:
- Los PDFs son las boletas/facturas (B005/F005) que se descargan de la
  plataforma y se suben antes de ejecutar. No se buscan en Gmail. Se unen con
  cada fila por el número de la factura. Una fila sin PDF no se carga: sale en
  no exitosos para subirla después.
- El DNI (boleta) o RUC (factura) del cliente sale del PDF.
- Una póliza nueva se crea con ramo SOAT y producto SOAT.
- Las notas de crédito no se automatizan (se registran a mano).
"""

from types import SimpleNamespace

from app.automation.protecta_vida_ley_poliza import crear_poliza_protecta_ramo
from app.core.logger import logger
from app.extractors.protecta_soat_pdf_extractor import extraer_datos_pdf_protecta_soat
from app.models.protecta_soat import PRODUCTO_PROTECTA_SOAT, RAMO_PROTECTA_SOAT
from app.workflows.protecta_batch_workflow import ProtectaBatchWorkflow


def mensaje_falta_pdf_soat(registro) -> str:
    return (
        f"Falta la boleta/factura SOAT {getattr(registro, 'aviso_original', '')}: "
        "súbela en 'Subir PDFs no encontrados' o desde el inicio."
    )


class _SinPdfSoat:
    """SOAT no busca en Gmail: si la fila no tiene PDF subido, no se carga."""

    def run(self, registro):
        mensaje = mensaje_falta_pdf_soat(registro)
        logger.warning("SOAT {}: {}", registro.aviso_original, mensaje)
        return SimpleNamespace(success=False, message=mensaje, error=mensaje, pdf_path=None, pdf_data=None)


class ProtectaSoatBatchWorkflow(ProtectaBatchWorkflow):
    # Igual que SCTR y Vida Ley: si la póliza ya existía, se revisa el importe
    # de comisión del aviso.
    revisa_importe_comision = True

    def __init__(self, permitir_crear_poliza: bool = True):
        super().__init__(permitir_crear_poliza=permitir_crear_poliza)
        self.pdf_workflow = _SinPdfSoat()

    def _mensaje_pdf_no_encontrado(self, registro) -> str:
        return mensaje_falta_pdf_soat(registro)

    def _extraer_datos_pdf(self, pdf_path, registro):
        datos = extraer_datos_pdf_protecta_soat(pdf_path)
        datos.aviso_original = registro.aviso_original
        datos.aviso_limpio = registro.aviso_limpio
        return datos

    def _antes_de_subir_trama(self, page, registros, pdf_data_por_aviso) -> None:
        """Completa el DNI/RUC de cada fila con el de su boleta/factura."""
        for registro in registros:
            pdf_data = pdf_data_por_aviso.get(registro.aviso_limpio)
            if pdf_data and not registro.ruc:
                registro.ruc = pdf_data.ruc or ""
            if pdf_data and registro.poliza_certf and pdf_data.poliza_certf != registro.poliza_certf:
                logger.warning(
                    "SOAT {}: la liquidación dice póliza {} y la boleta {}. Se usa la de la boleta.",
                    registro.aviso_original,
                    registro.poliza_certf,
                    pdf_data.poliza_certf,
                )

    def _nc_sin_pdf(self, registro) -> bool:
        return False

    def _crear_poliza(self, page, registro, pdf_data) -> bool:
        return crear_poliza_protecta_ramo(
            page,
            registro,
            pdf_data,
            ramo=RAMO_PROTECTA_SOAT,
            producto=PRODUCTO_PROTECTA_SOAT,
            nombre="SOAT",
        )
