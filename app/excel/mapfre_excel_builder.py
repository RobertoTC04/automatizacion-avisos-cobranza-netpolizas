from pathlib import Path

from app.excel.protecta_excel_builder import (
    TEMPLATE_PATH,
    generar_excel_protecta,
    obtener_output_path,
)
from app.models.mapfre import MapfreRecord
from app.models.mapfre_pdf_data import MapfrePdfData


def validar_datos_para_excel_mapfre(
    registros: list[MapfreRecord],
    pdf_data_por_aviso: dict[str, MapfrePdfData] | None,
) -> None:
    if not registros:
        raise ValueError("No hay registros MAPFRE para generar Excel.")

    pdf_data_por_aviso = pdf_data_por_aviso or {}
    errores: list[str] = []

    for registro in registros:
        pdf_data = pdf_data_por_aviso.get(registro.aviso_limpio)
        faltantes: list[str] = []

        if not pdf_data:
            faltantes.append("datos_pdf")
        else:
            if not pdf_data.poliza_certf:
                faltantes.append("poliza_certf")
            if not pdf_data.aviso_limpio:
                faltantes.append("aviso_limpio")
            if not pdf_data.fecha_emision:
                faltantes.append("fecha_emision")
            if not pdf_data.vigencia_inicio:
                faltantes.append("vigencia_inicio")
            if not pdf_data.vigencia_fin:
                faltantes.append("vigencia_fin")

        if registro.prima_neta is None:
            faltantes.append("prima_neta_ocr")
        if not registro.fecha_pago:
            faltantes.append("fecha_pago_ocr")

        if faltantes:
            errores.append(
                f"{registro.aviso_original} | póliza={getattr(pdf_data, 'poliza_certf', None)} "
                f"| faltan={', '.join(faltantes)}"
            )

    if errores:
        raise ValueError(
            "No se puede generar Excel MAPFRE porque faltan datos obligatorios:\n"
            + "\n".join(f"- {item}" for item in errores)
        )


def generar_excel_mapfre(
    registros: list[MapfreRecord],
    pdf_data_por_aviso: dict[str, MapfrePdfData] | None = None,
    template_path: Path = TEMPLATE_PATH,
    output_path: Path | None = None,
) -> Path:
    """Genera la Trama Primas universal para MAPFRE.

    La prima neta y fecha de pago vienen de la imagen/OCR. La póliza y fechas
    contractuales vienen exclusivamente del PDF seleccionado por aviso exacto.
    """
    validar_datos_para_excel_mapfre(registros, pdf_data_por_aviso)

    if output_path is None:
        output_path = obtener_output_path("mapfre_trama_generada")

    return generar_excel_protecta(
        registros=registros,
        pdf_data_por_aviso=pdf_data_por_aviso,
        template_path=template_path,
        output_path=output_path,
        fechas_como_excel=True,
    )
