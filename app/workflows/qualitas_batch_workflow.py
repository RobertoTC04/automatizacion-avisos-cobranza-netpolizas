"""Flujo Quálitas (seguros vehiculares).

Es el mismo flujo masivo de Protecta (avisos ya registrados, Trama, cliente,
póliza, PDF), con estas diferencias:
- Los PDFs no llegan al correo: son las boletas/facturas de cada recibo que el
  usuario sube antes de ejecutar (sueltas o dentro del .zip que descarga).
  Se unen con cada fila por el número de recibo. Una fila sin PDF no se carga.
- El DNI/RUC del cliente sale de la boleta (la liquidación no lo trae).
- Una póliza nueva se crea como Quálitas / VEHICULOS / AUTOMOVILES | VEHICULAR
  con el producto que elige el usuario.
- Filas con Recibo 0000000000: el recibo real sale del PDF del aviso.
- Por cada aviso se suben dos PDFs: el del aviso y el de la póliza. Después se
  registra la placa del vehículo en Extracto (Materia Asegurada) si no está.
"""

from types import SimpleNamespace

from app.automation.primas import buscar_aviso_en_primas_y_abrir_pdf
from app.automation.qualitas_extracto import registrar_vehiculo_extracto
from app.automation.qualitas_poliza import crear_poliza_qualitas
from app.automation.upload_pdf import subir_pdf_aviso_si_no_existe
from app.core.logger import logger
from app.extractors.qualitas_pdf_extractor import extraer_datos_pdf_qualitas
from app.workflows.protecta_batch_workflow import ProtectaBatchWorkflow


def mensaje_falta_pdf_qualitas(registro) -> str:
    return (
        f"Falta la boleta/factura del recibo {getattr(registro, 'aviso_limpio', '')}: "
        "súbela (PDF o .zip) en 'Subir PDFs no encontrados' o desde el inicio."
    )


class _SinPdfQualitas:
    """Quálitas no busca en Gmail: si la fila no tiene PDF subido, no se carga."""

    def run(self, registro):
        mensaje = mensaje_falta_pdf_qualitas(registro)
        logger.warning("Quálitas {}: {}", registro.aviso_limpio, mensaje)
        return SimpleNamespace(success=False, message=mensaje, error=mensaje, pdf_path=None, pdf_data=None)


class QualitasBatchWorkflow(ProtectaBatchWorkflow):
    # La revisión del importe de comisión del aviso es solo para SCTR.
    revisa_importe_comision = False

    def __init__(self, permitir_crear_poliza: bool = True):
        super().__init__(permitir_crear_poliza=permitir_crear_poliza)
        self.pdf_workflow = _SinPdfQualitas()

    def _mensaje_pdf_no_encontrado(self, registro) -> str:
        return mensaje_falta_pdf_qualitas(registro)

    def _extraer_datos_pdf(self, pdf_path, registro):
        return extraer_datos_pdf_qualitas(pdf_path)

    def _antes_de_subir_trama(self, page, registros, pdf_data_por_aviso) -> None:
        """Completa el DNI/RUC de cada fila con el de su boleta y avisa diferencias de póliza."""
        for registro in registros:
            pdf_data = pdf_data_por_aviso[registro.aviso_limpio]
            if not registro.ruc:
                registro.ruc = pdf_data.ruc or ""
            if registro.poliza_certf and pdf_data.poliza_certf != registro.poliza_certf:
                logger.warning(
                    "Quálitas recibo {}: la liquidación dice póliza {} y la boleta {}. Se usa la de la boleta.",
                    registro.aviso_limpio,
                    registro.poliza_certf,
                    pdf_data.poliza_certf,
                )

    def _crear_poliza(self, page, registro, pdf_data) -> bool:
        return crear_poliza_qualitas(page=page, registro=registro, pdf_data=pdf_data)

    def _subir_pdf_si_corresponde(self, page, registro, pdf_path) -> tuple[bool, bool]:
        """PDF del aviso, luego PDF de la póliza y, al final, la placa en Extracto."""
        resultado = super()._subir_pdf_si_corresponde(page=page, registro=registro, pdf_path=pdf_path)

        poliza_pdf = getattr(registro, "poliza_pdf_path", None)
        if poliza_pdf:
            try:
                buscar_aviso_en_primas_y_abrir_pdf(page, registro.aviso_limpio)
                if subir_pdf_aviso_si_no_existe(page, str(poliza_pdf)):
                    logger.info("Quálitas {}: PDF de la póliza subido.", registro.aviso_limpio)
                else:
                    logger.info("Quálitas {}: el PDF de la póliza ya estaba subido.", registro.aviso_limpio)
            except Exception as error:
                logger.warning(
                    "Quálitas {}: no se pudo subir el PDF de la póliza ({}). Súbelo a mano.",
                    registro.aviso_limpio,
                    error,
                )
        else:
            logger.warning(
                "Quálitas {}: no se subió el PDF de la póliza {} (no estaba entre los PDFs). Súbelo a mano.",
                registro.aviso_limpio,
                registro.poliza_certf,
            )

        vehiculo = getattr(registro, "vehiculo", None)
        if vehiculo:
            ok, mensaje = registrar_vehiculo_extracto(page, registro.aviso_limpio, vehiculo)
            (logger.info if ok else logger.warning)("Quálitas {}: {}", registro.aviso_limpio, mensaje)
        else:
            logger.warning(
                "Quálitas {}: sin PDF de la póliza no se puede registrar la placa en Extracto.",
                registro.aviso_limpio,
            )
        return resultado
