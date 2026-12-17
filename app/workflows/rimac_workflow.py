from dataclasses import dataclass, replace
from pathlib import Path

from app.core.logger import logger
from app.gmail.gmail_service import GmailService
from app.gmail.rimac_pdf_selector import seleccionar_pdf_rimac_desde_mensaje
from app.models.rimac import RimacRecord
from app.models.rimac_pdf_data import RimacPdfData


@dataclass
class RimacWorkflowResult:
    success: bool
    message: str
    aviso: str
    pdf_path: Path | None = None
    pdf_data: RimacPdfData | None = None
    error: str | None = None


def fusionar_pdf_data_con_registro_rimac(
    registro: RimacRecord,
    pdf_data: RimacPdfData,
) -> RimacPdfData:
    """
    Rímac puede traer datos repartidos entre TXT y PDF.

    Reglas:
    - PDF manda para aviso, póliza y fechas.
    - TXT manda como respaldo para prima neta, compañía, ramo/producto y cliente.
    - compañía/ramo/producto NO van al Excel; solo sirven si se crea póliza.
    """
    prima_pdf = pdf_data.prima_neta
    if prima_pdf is not None:
        # Protección adicional por si algún PDF leyó el número de aviso como prima.
        if abs(float(prima_pdf)) >= 10_000_000 or str(int(abs(float(prima_pdf)))) == registro.aviso_limpio:
            prima_pdf = None

    return replace(
        pdf_data,
        compania=pdf_data.compania or registro.compania,
        ramo=pdf_data.ramo or registro.ramo,
        producto=pdf_data.producto or registro.producto,
        concepto=pdf_data.concepto or registro.producto_txt,
        cliente=pdf_data.cliente or registro.cliente,
        fecha_emision=pdf_data.fecha_emision or registro.fecha_pago,
        # En devoluciones/EXTR el signo y el importe del TXT son la fuente
        # oficial del movimiento. Un PDF puede mostrar la prima original
        # positiva, por lo que no debe sobrescribir la devolución.
        prima_neta=(
            registro.prima_neta
            if (registro.tipo or "").upper() == "EXTR" or registro.prima_neta < 0
            else (prima_pdf if prima_pdf is not None else registro.prima_neta)
        ),
    )


def construir_queries_gmail_rimac(registro: RimacRecord) -> list[str]:
    """
    Rímac se busca solo por aviso de cobranza.
    No buscar por póliza para evitar ruido.
    """
    candidatos = [
        registro.aviso_limpio,
        f'"{registro.aviso_limpio}"',
    ]

    vistos = set()
    queries = []
    for query in candidatos:
        query = " ".join(str(query).split())
        if query and query not in vistos:
            vistos.add(query)
            queries.append(query)

    return queries


class RimacWorkflow:
    """
    Primera fase Rímac:
    - busca correos por aviso,
    - dentro de esos correos revisa solo PDFs que contengan 'Liquidacion' en el nombre,
    - lee cada PDF Liquidación,
    - descarga/renombra solo el PDF cuyo contenido contiene el aviso.
    """

    def __init__(self, gmail_service: GmailService | None = None):
        self.gmail_service = gmail_service or GmailService()

    def run(self, registro: RimacRecord) -> RimacWorkflowResult:
        logger.info(
            "Iniciando workflow Rímac para aviso: "
            f"{registro.aviso_limpio} | Póliza: {registro.poliza_certf}"
        )

        try:
            self.gmail_service.connect()
            mensajes_por_id = {}

            for query in construir_queries_gmail_rimac(registro):
                logger.info(f"Buscando correo Rímac con query: {query}")
                mensajes = self.gmail_service.buscar_correos(query)
                for mensaje_ref in mensajes or []:
                    mensaje_id = mensaje_ref.get("id")
                    if mensaje_id:
                        mensajes_por_id[mensaje_id] = mensaje_ref

                if mensajes_por_id:
                    break

            if not mensajes_por_id:
                return RimacWorkflowResult(
                    success=False,
                    message="No se encontraron correos candidatos para el aviso Rímac.",
                    aviso=registro.aviso_limpio,
                )

            logger.info(f"Correos candidatos Rímac únicos: {len(mensajes_por_id)}")

            for mensaje_ref in mensajes_por_id.values():
                mensaje = self.gmail_service.obtener_correo(mensaje_ref["id"])
                seleccionado = seleccionar_pdf_rimac_desde_mensaje(
                    service=self.gmail_service.service,
                    mensaje=mensaje,
                    registro=registro,
                )

                if seleccionado:
                    pdf_path, pdf_data = seleccionado
                    pdf_data = fusionar_pdf_data_con_registro_rimac(registro, pdf_data)

                    # Solo el mensaje cuyo PDF Liquidación contiene el aviso
                    # correcto se marca como leído.
                    self.gmail_service.marcar_como_leido(mensaje_ref["id"])

                    return RimacWorkflowResult(
                        success=True,
                        message="PDF Rímac Liquidación descargado por coincidencia de contenido.",
                        aviso=registro.aviso_limpio,
                        pdf_path=pdf_path,
                        pdf_data=pdf_data,
                    )

            return RimacWorkflowResult(
                success=False,
                message="Se encontraron correos, pero ningún PDF Liquidación contenía el aviso Rímac.",
                aviso=registro.aviso_limpio,
            )

        except Exception as error:
            logger.exception("Error ejecutando workflow Rímac")
            return RimacWorkflowResult(
                success=False,
                message="Error ejecutando workflow Rímac.",
                aviso=registro.aviso_limpio,
                error=str(error),
            )
