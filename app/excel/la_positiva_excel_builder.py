from pathlib import Path

from app.excel.protecta_excel_builder import TEMPLATE_PATH, generar_excel_protecta, obtener_output_path
from app.models.la_positiva import LaPositivaRecord
from app.models.la_positiva_pdf_data import LaPositivaPdfData


def validar_datos_para_excel_la_positiva(
    registros: list[LaPositivaRecord],
    pdf_data_por_aviso: dict[str, LaPositivaPdfData] | None,
) -> None:
    if not registros:
        raise ValueError("No hay registros La Positiva para generar Excel.")
    pdf_data_por_aviso = pdf_data_por_aviso or {}
    errores: list[str] = []
    for registro in registros:
        pdf = pdf_data_por_aviso.get(registro.aviso_limpio)
        faltantes: list[str] = []
        if not pdf:
            faltantes.append("datos_pdf")
        else:
            for name in ("poliza_certf", "aviso_limpio", "fecha_emision", "vigencia_inicio", "vigencia_fin"):
                if not getattr(pdf, name, None):
                    faltantes.append(name)
        if registro.prima_neta is None:
            faltantes.append("prima_neta_txt")
        if not registro.fecha_pago:
            faltantes.append("fecha_pago_txt")
        if faltantes:
            errores.append(f"{registro.aviso_limpio} | póliza={registro.poliza_certf} | faltan={', '.join(faltantes)}")
    if errores:
        raise ValueError("No se puede generar Excel La Positiva porque faltan datos obligatorios:\n" + "\n".join(f"- {x}" for x in errores))


def generar_excel_la_positiva(
    registros: list[LaPositivaRecord],
    pdf_data_por_aviso: dict[str, LaPositivaPdfData] | None = None,
    template_path: Path = TEMPLATE_PATH,
    output_path: Path | None = None,
) -> Path:
    validar_datos_para_excel_la_positiva(registros, pdf_data_por_aviso)
    if output_path is None:
        output_path = obtener_output_path("la_positiva_trama_generada")
    # Reutiliza la plantilla oficial y la misma normalización pywin32. Uu
    return generar_excel_protecta(
        registros=registros,
        pdf_data_por_aviso=pdf_data_por_aviso,
        template_path=template_path,
        output_path=output_path,
        fechas_como_excel=True,
    )
