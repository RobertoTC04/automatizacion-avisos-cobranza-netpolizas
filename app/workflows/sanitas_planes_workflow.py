"""Punto de entrada del botón Sanitas: reparte los registros según su plan.

- SCTR Salud -> SanitasBatchWorkflow (el flujo de siempre, sin cambios).
- Potestativo Familiar / Plan Regular -> SanitasEpsBatchWorkflow.

Si el texto solo trae SCTR Salud, se ejecuta exactamente el flujo anterior.
Si trae ambos tipos, se ejecuta cada flujo con sus registros y se juntan
los resultados en una sola respuesta.
"""

from app.models.sanitas_batch_result import SanitasBatchResult
from app.models.sanitas_eps import SanitasEpsRecord
from app.workflows.sanitas_batch_workflow import SanitasBatchWorkflow
from app.workflows.sanitas_eps_batch_workflow import SanitasEpsBatchWorkflow


def es_registro_sanitas_eps(registro) -> bool:
    return isinstance(registro, SanitasEpsRecord)


class _PdfWorkflowPorPlan:
    """Envía cada registro a la búsqueda de PDF de su plan (SCTR o EPS)."""

    def __init__(self, sctr, eps):
        self.sctr = sctr
        self.eps = eps

    def run(self, registro):
        return (self.eps if es_registro_sanitas_eps(registro) else self.sctr).run(registro)


class SanitasPlanesWorkflow:
    def __init__(self, permitir_crear_poliza: bool = True):
        self.sctr = SanitasBatchWorkflow(permitir_crear_poliza=permitir_crear_poliza)
        self.eps = SanitasEpsBatchWorkflow(permitir_crear_poliza=permitir_crear_poliza)
        self._pdf_workflow = _PdfWorkflowPorPlan(self.sctr.pdf_workflow, self.eps.pdf_workflow)

    @property
    def pdf_workflow(self):
        return self._pdf_workflow

    @pdf_workflow.setter
    def pdf_workflow(self, valor):
        # La recuperación manual reemplaza la búsqueda de PDFs por los archivos
        # subidos; se aplica a ambos flujos.
        self._pdf_workflow = valor

    def run(self, registros: list) -> SanitasBatchResult:
        self.sctr.pdf_workflow = self._pdf_workflow
        self.eps.pdf_workflow = self._pdf_workflow

        registros_eps = [r for r in registros if es_registro_sanitas_eps(r)]
        registros_sctr = [r for r in registros if not es_registro_sanitas_eps(r)]

        if not registros_eps:
            return self.sctr.run(registros_sctr)
        if not registros_sctr:
            return self.eps.run(registros_eps)

        resultado_sctr = self.sctr.run(registros_sctr)
        resultado_eps = self.eps.run(registros_eps)
        return SanitasBatchResult(
            total_detectados=resultado_sctr.total_detectados + resultado_eps.total_detectados,
            total_con_pdf=resultado_sctr.total_con_pdf + resultado_eps.total_con_pdf,
            exitosos=resultado_sctr.exitosos + resultado_eps.exitosos,
            pendientes_cliente=resultado_sctr.pendientes_cliente + resultado_eps.pendientes_cliente,
            fallidos=resultado_sctr.fallidos + resultado_eps.fallidos,
        )
