from dataclasses import replace
from pathlib import Path

from app.excel.protecta_excel_builder import (
    TEMPLATE_PATH,
    generar_excel_protecta,
    obtener_output_path,
)
from app.models.rimac import RimacRecord
from app.models.rimac_pdf_data import RimacPdfData



def preparar_registros_para_excel_rimac(
    registros: list[RimacRecord],
    pdf_data_por_aviso: dict[str, RimacPdfData] | None,
) -> list[RimacRecord]:
    """Completa solo datos operativos demostrables antes de generar la Trama.

    Los movimientos EXTR pueden llegar sin fecha de pago en el reporte resumido.
    En ese caso se usa la fecha de emisión del PDF correcto como fecha operativa
    de la devolución. No se reutiliza la fecha de otra fila ni se inventa una.
    """
    pdf_data_por_aviso = pdf_data_por_aviso or {}
    preparados: list[RimacRecord] = []

    for registro in registros:
        if registro.fecha_pago:
            preparados.append(registro)
            continue

        pdf_data = pdf_data_por_aviso.get(registro.aviso_limpio)
        es_devolucion = (registro.tipo or "").upper() == "EXTR" or registro.prima_neta < 0
        fecha_fallback = pdf_data.fecha_emision if pdf_data and es_devolucion else None

        if fecha_fallback:
            preparados.append(replace(registro, fecha_pago=fecha_fallback))
        else:
            preparados.append(registro)

    return preparados

def validar_datos_para_excel_rimac(
    registros: list[RimacRecord],
    pdf_data_por_aviso: dict[str, RimacPdfData] | None,
) -> None:
    """
    Valida lo mínimo antes de generar la Trama Primas Rímac.

    Rímac usa la misma plantilla universal de NetPolizas. Para no subir una
    trama incompleta, cada aviso incluido debe tener fechas reales obtenidas
    del PDF o de una regla de fallback explícita.

    Nota: compañía/ramo/producto NO van al Excel; solo sirven para crear póliza.
    """
    if not registros:
        raise ValueError("No hay registros Rímac para generar Excel.")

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
            if pdf_data.prima_neta is None:
                faltantes.append("prima_neta")

        if not registro.fecha_pago:
            faltantes.append("fecha_pago_txt")

        if faltantes:
            errores.append(
                f"{registro.aviso_original} | póliza={registro.poliza_certf} | faltan={', '.join(faltantes)}"
            )

    if errores:
        detalle = "\n".join(f"- {error}" for error in errores)
        raise ValueError(
            "No se puede generar Excel Rímac porque faltan datos obligatorios:\n"
            f"{detalle}\n"
            "Revisa el PDF Liquidación o agrega una regla de extracción/fallback antes de subir Trama."
        )


def generar_excel_rimac(
    registros: list[RimacRecord],
    pdf_data_por_aviso: dict[str, RimacPdfData] | None = None,
    template_path: Path = TEMPLATE_PATH,
    output_path: Path | None = None,
) -> Path:
    """
    Genera Trama Primas Rímac usando la plantilla universal de NetPolizas.

    No escribe compañía, ramo ni producto. Esos datos solo son para crear póliza.
    Las fechas se escriben como fechas reales de Excel para evitar el error 1900.
    """
    registros_preparados = preparar_registros_para_excel_rimac(registros, pdf_data_por_aviso)
    validar_datos_para_excel_rimac(registros_preparados, pdf_data_por_aviso)

    if output_path is None:
        output_path = obtener_output_path("rimac_trama_generada")

    return generar_excel_protecta(
        registros=registros_preparados,
        pdf_data_por_aviso=pdf_data_por_aviso,
        template_path=template_path,
        output_path=output_path,
        fechas_como_excel=True,
    )
