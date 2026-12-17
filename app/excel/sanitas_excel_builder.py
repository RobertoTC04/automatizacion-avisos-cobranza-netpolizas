from pathlib import Path

from app.excel.protecta_excel_builder import (
    TEMPLATE_PATH,
    generar_excel_protecta,
    obtener_output_path,
)
from app.models.sanitas import SanitasRecord
from app.models.sanitas_pdf_data import SanitasPdfData


def generar_excel_sanitas(
    registros: list[SanitasRecord],
    pdf_data_por_aviso: dict[str, SanitasPdfData] | None = None,
    template_path: Path = TEMPLATE_PATH,
    output_path: Path | None = None,
) -> Path:
    """
    Genera Trama Primas para Sanitas usando la misma plantilla oficial de NetPolizas.

    Por ahora reutiliza el builder probado de Protecta porque los encabezados y columnas
    son los mismos. Se mantiene este wrapper para que Sanitas tenga su propio punto de
    entrada sin duplicar lógica ni romper Protecta.
    """
    if output_path is None:
        output_path = obtener_output_path("sanitas_trama_generada")

    return generar_excel_protecta(
        registros=registros,
        pdf_data_por_aviso=pdf_data_por_aviso,
        template_path=template_path,
        output_path=output_path,
        fechas_como_excel=True,
    )
