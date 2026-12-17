"""Punto de entrada del botón Protecta: reparte los registros según el ramo.

- SCTR -> ProtectaBatchWorkflow (el flujo de siempre, sin cambios).
- Vida Ley Trabajadores -> ProtectaVidaLeyBatchWorkflow.
- SOAT -> ProtectaSoatBatchWorkflow.

Si el texto solo trae SCTR, se ejecuta exactamente el flujo anterior.
"""

from app.models.protecta_batch_result import ProtectaBatchResult
from app.models.protecta_soat import es_registro_protecta_soat
from app.models.protecta_vida_ley import es_registro_protecta_vida_ley
from app.workflows.protecta_batch_workflow import ProtectaBatchWorkflow
from app.workflows.protecta_soat_batch_workflow import ProtectaSoatBatchWorkflow
from app.workflows.protecta_vida_ley_batch_workflow import ProtectaVidaLeyBatchWorkflow


def _ramo(registro) -> str:
    if es_registro_protecta_vida_ley(registro):
        return "vida_ley"
    if es_registro_protecta_soat(registro):
        return "soat"
    return "sctr"


class _PdfWorkflowPorRamo:
    """Envía cada registro a la búsqueda de PDF de su ramo (SCTR, Vida Ley o SOAT)."""

    def __init__(self, por_ramo: dict):
        self.por_ramo = por_ramo

    def run(self, registro):
        return self.por_ramo[_ramo(registro)].run(registro)


class ProtectaPlanesWorkflow:
    def __init__(self, permitir_crear_poliza: bool = True):
        self.sctr = ProtectaBatchWorkflow(permitir_crear_poliza=permitir_crear_poliza)
        self.vida_ley = ProtectaVidaLeyBatchWorkflow(permitir_crear_poliza=permitir_crear_poliza)
        self.soat = ProtectaSoatBatchWorkflow(permitir_crear_poliza=permitir_crear_poliza)
        self._pdf_workflow = _PdfWorkflowPorRamo(
            {
                "sctr": self.sctr.pdf_workflow,
                "vida_ley": self.vida_ley.pdf_workflow,
                "soat": self.soat.pdf_workflow,
            }
        )

    @property
    def pdf_workflow(self):
        return self._pdf_workflow

    @pdf_workflow.setter
    def pdf_workflow(self, valor):
        # Los PDFs subidos (al inicio o en "Subir PDFs no encontrados")
        # reemplazan la búsqueda de PDFs en todos los flujos.
        self._pdf_workflow = valor

    def run(self, registros: list) -> ProtectaBatchResult:
        flujos = {"sctr": self.sctr, "vida_ley": self.vida_ley, "soat": self.soat}
        for flujo in flujos.values():
            flujo.pdf_workflow = self._pdf_workflow

        grupos = {ramo: [r for r in registros if _ramo(r) == ramo] for ramo in flujos}
        con_registros = [ramo for ramo, grupo in grupos.items() if grupo]

        if not con_registros:
            return self.sctr.run([])
        if len(con_registros) == 1:
            ramo = con_registros[0]
            return flujos[ramo].run(grupos[ramo])

        resultados = [flujos[ramo].run(grupos[ramo]) for ramo in con_registros]
        return ProtectaBatchResult(
            total_detectados=sum(r.total_detectados for r in resultados),
            total_con_pdf=sum(r.total_con_pdf for r in resultados),
            exitosos=[item for r in resultados for item in r.exitosos],
            pendientes_cliente=[item for r in resultados for item in r.pendientes_cliente],
            fallidos=[item for r in resultados for item in r.fallidos],
        )
