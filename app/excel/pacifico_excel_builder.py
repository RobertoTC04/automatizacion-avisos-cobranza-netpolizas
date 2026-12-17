from pathlib import Path

from app.excel.protecta_excel_builder import (
    TEMPLATE_PATH,
    generar_excel_protecta,
    obtener_output_path,
)
from app.models.pacifico import PacificoRecord
from app.models.pacifico_pdf_data import PacificoPdfData
from app.workflows.pacifico_workflow import prima_total_pacifico


def generar_excel_pacifico(
    registros: list[PacificoRecord],
    pdf_data_por_aviso: dict[str, PacificoPdfData] | None = None,
    template_path: Path = TEMPLATE_PATH,
    output_path: Path | None = None,
) -> Path:
    """
    Genera Trama Primas para Pacífico usando la plantilla universal de NetPolizas.

    Cuidado:
    - NO escribe compañía, ramo ni producto en el Excel.
    - Esos datos solo son para crear póliza si el aviso no aparece.
    - Se reutiliza el builder probado porque las columnas de carga masiva son las mismas.
    - Las fechas se escriben como fechas reales de Excel para evitar el error 1900.
    """
    if output_path is None:
        output_path = obtener_output_path("pacifico_trama_generada")

    return generar_excel_protecta(
        registros=registros,
        pdf_data_por_aviso=pdf_data_por_aviso,
        template_path=template_path,
        output_path=output_path,
        fechas_como_excel=True,
        ajustar_fila=ajustar_fila_pacifico,
    )


def tipo_doc_pacifico(registro: PacificoRecord) -> str | None:
    """TIPO_DOC según la liquidación: ENDOSO / LIQ. PRIMA (renovación) / devolución."""
    if registro.prima_neta is not None and float(registro.prima_neta) < 0:
        return "DEVOLUCION"
    tipo = (registro.tipo_movimiento or "").upper()
    if "ENDOSO" in tipo:
        return "ENDOSO"
    if "LIQ" in tipo:
        return "RENOVACION"
    return None


def ajustar_fila_pacifico(ws, row: int, registro: PacificoRecord, pdf_data: PacificoPdfData | None) -> None:
    """
    Reglas Pacífico para la trama:
    - PRIMA_NETA (J) = la de la liquidación, siempre.
    - PRIMA_TOTAL (K) = la del PDF del aviso; sin PDF, prima neta x 1.18.
    - TIPO_DOC (C) = lo que dice la liquidación (ENDOSO / LIQ. PRIMA), no la fórmula.
    """
    prima_neta = round(float(registro.prima_neta), 2)
    prima_total_pdf = getattr(pdf_data, "prima_total", None) if pdf_data else None
    ws[f"J{row}"] = prima_neta
    ws[f"K{row}"] = prima_total_pacifico(prima_neta, prima_total_pdf)

    tipo = tipo_doc_pacifico(registro)
    if tipo:
        ws[f"C{row}"] = tipo
