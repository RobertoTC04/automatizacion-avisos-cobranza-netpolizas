"""Flujo Sanitas para planes EPS: Potestativo Familiar y Plan Regular.

Usa exactamente el mismo flujo masivo que SCTR Salud (revisión de avisos ya
registrados, Gmail, trama, póliza, PDF). Solo cambian tres piezas:
- el PDF se busca y valida con el prefijo "EPS" (solo los números);
- el PDF se lee con el lector de boletas/facturas EPS;
- la póliza se crea con el ramo y producto de cada plan.
"""

from app.automation.crear_poliza_sanitas_eps import crear_poliza_sanitas_eps
from app.extractors.sanitas_eps_pdf_extractor import extraer_datos_pdf_sanitas_eps
from app.models.sanitas_eps import PREFIJO_AVISO_SANITAS_EPS
from app.workflows.sanitas_batch_workflow import SanitasBatchWorkflow
from app.workflows.sanitas_workflow import SanitasWorkflow


class SanitasEpsWorkflow(SanitasWorkflow):
    """Búsqueda en Gmail de la boleta/factura (o nota de crédito) de un aviso EPS."""

    prefijo_aviso = PREFIJO_AVISO_SANITAS_EPS

    def run(self, registro):
        # "EPS" para boletas/facturas; "F002" para una devolución de Plan Regular.
        self.prefijo_aviso = getattr(registro, "prefijo_aviso", None) or PREFIJO_AVISO_SANITAS_EPS
        return super().run(registro)


class SanitasEpsBatchWorkflow(SanitasBatchWorkflow):
    # En Plan Regular el PDF de la nota de crédito sí se sube a NetPolizas.
    sube_pdf_nota_credito = True
    # Potestativo Familiar y Plan Regular: se revisa el importe de comisión
    # del aviso igual que en SCTR Salud (póliza existente con liquidación).
    revisa_importe_comision = True

    def __init__(self, permitir_crear_poliza: bool = True):
        super().__init__(permitir_crear_poliza=permitir_crear_poliza)
        self.pdf_workflow = SanitasEpsWorkflow()

    def _extraer_datos_pdf(self, pdf_path, registro):
        return extraer_datos_pdf_sanitas_eps(pdf_path, aviso_hint=registro.aviso_original)

    def _crear_poliza(self, page, registro, pdf_data) -> bool:
        return crear_poliza_sanitas_eps(page=page, registro=registro, pdf_data=pdf_data)
