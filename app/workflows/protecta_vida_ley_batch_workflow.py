"""Flujo Protecta Vida Ley Trabajadores.

Es el mismo flujo de Protecta SCTR, con estas diferencias:
- Los PDFs no se buscan en Gmail: son los PDFs de las pólizas que se suben
  antes de ejecutar. Se unen con cada fila por póliza (y prima). Una fila
  sin PDF no se carga: sale en no exitosos para subirlo después.
- La póliza existente no se toca: después de la Trama se revisa el importe
  de comisión del aviso, igual que en SCTR.
- Una póliza nueva se crea con ramo VIDA - LEY y producto EMPLEADOS / OBREROS.
"""

from types import SimpleNamespace

from app.automation.protecta_vida_ley_poliza import crear_poliza_protecta_vida_ley
from app.core.logger import logger
from app.extractors.protecta_vida_ley_pdf_extractor import extraer_datos_pdf_protecta_vida_ley
from app.workflows.protecta_batch_workflow import ProtectaBatchWorkflow


def mensaje_falta_pdf_vida_ley(registro) -> str:
    return (
        f"Falta el PDF de la póliza {getattr(registro, 'poliza_certf', '')}: "
        "súbelo en 'Subir PDFs no encontrados' o desde el inicio."
    )


class _SinPdfVidaLey:
    """Vida Ley no busca en Gmail: si la fila no tiene PDF subido, no se carga."""

    def run(self, registro):
        mensaje = mensaje_falta_pdf_vida_ley(registro)
        logger.warning("Vida Ley {}: {}", registro.aviso_original, mensaje)
        return SimpleNamespace(success=False, message=mensaje, error=mensaje, pdf_path=None, pdf_data=None)


class ProtectaVidaLeyBatchWorkflow(ProtectaBatchWorkflow):
    # Igual que SCTR: no se toca la póliza; se revisa el importe de comisión
    # del aviso cuando la póliza ya existía (también en notas de crédito).
    revisa_importe_comision = True

    def __init__(self, permitir_crear_poliza: bool = True):
        super().__init__(permitir_crear_poliza=permitir_crear_poliza)
        self.pdf_workflow = _SinPdfVidaLey()

    def _mensaje_pdf_no_encontrado(self, registro) -> str:
        return mensaje_falta_pdf_vida_ley(registro)

    def _extraer_datos_pdf(self, pdf_path, registro):
        datos = extraer_datos_pdf_protecta_vida_ley(pdf_path)
        datos.aviso_original = registro.aviso_original
        datos.aviso_limpio = registro.aviso_limpio
        if not registro.ruc:
            registro.ruc = datos.ruc or ""
        return datos

    def _nc_sin_pdf(self, registro) -> bool:
        # Vida Ley: la nota de crédito (FC14) sigue el mismo camino que un
        # aviso normal, incluido subir el PDF de la póliza al aviso.
        return False

    def _crear_poliza(self, page, registro, pdf_data) -> bool:
        return crear_poliza_protecta_vida_ley(page=page, registro=registro, pdf_data=pdf_data)
