from dataclasses import dataclass, replace
from pathlib import Path

from app.core.logger import logger
from app.gmail.gmail_service import GmailService
from app.gmail.pacifico_pdf_selector import seleccionar_pdf_pacifico_desde_mensaje
from app.models.pacifico import PacificoRecord
from app.models.pacifico_pdf_data import PacificoPdfData


@dataclass
class PacificoWorkflowResult:
    success: bool
    message: str
    aviso: str
    pdf_path: Path | None = None
    pdf_data: PacificoPdfData | None = None
    error: str | None = None


def _cliente_placeholder(valor: str | None) -> bool:
    if not valor:
        return True
    normalizado = " ".join(str(valor).upper().split())
    return normalizado in {"CLIENTE SIN NOMBRE", "SIN NOMBRE", "NO IDENTIFICADO", "NO IDENTIFICADA"}


def prima_total_pacifico(prima_neta: float, prima_total_pdf: float | None) -> float:
    """Prima total para NetPolizas.

    Se usa la del PDF del aviso si corresponde a la prima neta de la liquidación
    (neta + derecho de emisión + IGV: entre 1x y 1.5x la neta). Si el PDF es de una
    sola cuota (Doc "4/12": boleta de 197.06 frente a una prima afecta anual de
    1,945.66) no cuadra y se usa prima neta x 1.18.
    """
    neta = float(prima_neta)
    if prima_total_pdf and neta > 0 and neta < float(prima_total_pdf) <= neta * 1.5:
        return round(float(prima_total_pdf), 2)
    if prima_total_pdf and neta < 0 and neta * 1.5 <= float(prima_total_pdf) < neta:
        return round(float(prima_total_pdf), 2)
    return round(neta * 1.18, 2)


def fusionar_pdf_data_con_registro_pacifico(
    registro: PacificoRecord,
    pdf_data: PacificoPdfData,
) -> PacificoPdfData:
    """
    Pacífico puede no traer todos los datos en el PDF.

    Regla:
    - PDF manda para aviso, póliza y fechas.
    - TXT/OCR manda SIEMPRE para la prima neta facturada.
    - La prima total es la del PDF del aviso; si el PDF no la trae, prima neta x 1.18.
    - TXT sirve como respaldo para compañía, ramo/producto, cliente y concepto.
    - compañía/ramo/producto NO van al Excel; solo ayudan si se debe crear póliza.

    Importante: la prima del PDF puede corresponder a otro cálculo, cuota o total del
    documento y no debe reemplazar el importe reportado en la liquidación de origen.
    """
    prima_neta_facturada = float(registro.prima_neta)
    prima_total_facturada = prima_total_pacifico(prima_neta_facturada, pdf_data.prima_total)

    if pdf_data.prima_neta is not None and abs(float(pdf_data.prima_neta) - prima_neta_facturada) > 0.01:
        logger.warning(
            "Prima Pacífico distinta entre TXT/OCR y PDF; se conservará la de entrada. "
            f"PDF={pdf_data.prima_neta} | TXT={prima_neta_facturada}"
        )

    return replace(
        pdf_data,
        compania=pdf_data.compania or registro.compania,
        ramo=pdf_data.ramo or registro.ramo,
        producto=pdf_data.producto or registro.producto,
        concepto=pdf_data.concepto or registro.concepto,
        cliente=pdf_data.cliente or (None if _cliente_placeholder(registro.cliente) else registro.cliente),
        prima_neta=prima_neta_facturada,
        prima_total=prima_total_facturada,
    )


def construir_queries_gmail_pacifico(
    registro: PacificoRecord,
    queries_extra: list[str] | None = None,
) -> list[str]:
    """
    Búsquedas Gmail para Pacífico.

    Regla de producción:
    - Primero buscar por aviso.
    - Luego por póliza.
    - Luego por póliza + aviso.
    - NO hacer búsquedas amplias tipo "PACIFICO filename:pdf", porque en batch
      puede traer 100+ correos y obligar a leer demasiados PDFs.

    Si alguna vez necesitas una búsqueda amplia para debug, agrégala manualmente
    en queries_extra desde el test, no como comportamiento por defecto.
    """
    candidatos = [
        registro.aviso_limpio,
        f'"{registro.aviso_limpio}"',
        registro.poliza_certf,
        f'"{registro.poliza_certf}"',
        f'{registro.poliza_certf} {registro.aviso_limpio}',
    ]

    if queries_extra:
        candidatos.extend(queries_extra)

    vistos = set()
    queries = []
    for query in candidatos:
        query = " ".join(str(query).split())
        if query and query not in vistos:
            vistos.add(query)
            queries.append(query)

    return queries


class PacificoWorkflow:
    """
    Primera fase Pacífico:
    - busca correos por varias queries,
    - revisa todos los PDFs adjuntos de todos los mensajes encontrados,
    - lee el contenido de cada PDF,
    - descarga/renombra solo el PDF que contiene el aviso.

    No sube Excel ni toca NetPolizas todavía.
    """

    def __init__(
        self,
        gmail_service: GmailService | None = None,
        queries_extra: list[str] | None = None,
    ):
        self.gmail_service = gmail_service or GmailService()
        self.queries_extra = queries_extra or []

    def run(self, registro: PacificoRecord) -> PacificoWorkflowResult:
        logger.info(
            "Iniciando workflow Pacífico para aviso: "
            f"{registro.aviso_limpio} | Póliza: {registro.poliza_certf}"
        )

        try:
            self.gmail_service.connect()
            mensajes_por_id = {}

            queries = construir_queries_gmail_pacifico(
                registro,
                queries_extra=self.queries_extra,
            )

            for query in queries:
                logger.info(f"Buscando correo Pacífico con query: {query}")
                mensajes = self.gmail_service.buscar_correos(query)
                for mensaje_ref in mensajes or []:
                    mensaje_id = mensaje_ref.get("id")
                    if mensaje_id:
                        mensajes_por_id[mensaje_id] = mensaje_ref

                # Si la búsqueda exacta por aviso ya encontró algo, no necesitamos
                # abrir demasiado el rango con queries genéricas.
                if mensajes_por_id and query in {registro.aviso_limpio, f'"{registro.aviso_limpio}"'}:
                    break

            if not mensajes_por_id:
                return PacificoWorkflowResult(
                    success=False,
                    message="No se encontraron correos candidatos para el aviso Pacífico.",
                    aviso=registro.aviso_limpio,
                )

            logger.info(f"Correos candidatos Pacífico únicos: {len(mensajes_por_id)}")

            for mensaje_ref in mensajes_por_id.values():
                mensaje = self.gmail_service.obtener_correo(mensaje_ref["id"])
                seleccionado = seleccionar_pdf_pacifico_desde_mensaje(
                    service=self.gmail_service.service,
                    mensaje=mensaje,
                    registro=registro,
                )

                if seleccionado:
                    pdf_path, pdf_data = seleccionado
                    pdf_data = fusionar_pdf_data_con_registro_pacifico(registro, pdf_data)

                    if _cliente_placeholder(pdf_data.cliente) or not pdf_data.ruc:
                        logger.error(
                            "Bloqueo de seguridad Pacífico: el PDF no confirmó cliente/documento. "
                            f"aviso={registro.aviso_limpio} | poliza={registro.poliza_certf}"
                        )
                        return PacificoWorkflowResult(
                            success=False,
                            message=(
                                "PDF Pacífico encontrado, pero no se confirmó de forma segura "
                                "el cliente y su documento. No se abrirá NetPolizas."
                            ),
                            aviso=registro.aviso_limpio,
                            pdf_path=pdf_path,
                            pdf_data=pdf_data,
                            error="IDENTIDAD_CLIENTE_NO_CONFIRMADA",
                        )

                    # Actualiza el registro lógico para que frontend/resultados usen
                    # la identidad confirmada por el PDF.
                    registro.cliente = pdf_data.cliente

                    # El selector ya confirmó el aviso dentro del PDF y guardó
                    # el archivo. Recién aquí se marca este mensaje como leído.
                    self.gmail_service.marcar_como_leido(mensaje_ref["id"])

                    return PacificoWorkflowResult(
                        success=True,
                        message="PDF Pacífico descargado por coincidencia de contenido.",
                        aviso=registro.aviso_limpio,
                        pdf_path=pdf_path,
                        pdf_data=pdf_data,
                    )

            return PacificoWorkflowResult(
                success=False,
                message="Se encontraron correos, pero ningún PDF contenía el aviso Pacífico.",
                aviso=registro.aviso_limpio,
            )

        except Exception as error:
            logger.exception("Error ejecutando workflow Pacífico")
            return PacificoWorkflowResult(
                success=False,
                message="Error ejecutando workflow Pacífico.",
                aviso=registro.aviso_limpio,
                error=str(error),
            )
