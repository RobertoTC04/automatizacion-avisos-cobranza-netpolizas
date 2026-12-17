from collections.abc import Callable
from copy import copy
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.formula.translate import Translator

from app.models.protecta import ProtectaRecord
from app.core.logger import logger
from app.core.credit_note import aviso_netpolizas_nota_credito

from app.models.protecta_pdf_data import ProtectaPdfData

from app.excel.excel_compat import normalizar_excel_con_microsoft_excel



TEMPLATE_PATH = Path("data/templates/PlantillaNetPolizas.xlsx")
OUTPUT_DIR = Path("data/output")

SHEET_NAME = "TRAMA"
TEMPLATE_ROW = 2

# Columnas que por ahora se llenan desde ProtectaRecord.
COL_AVISO = "B"
COL_PRIMA_TOTAL = "K"
COL_FECHA_PAGO = "O"

# Columnas que luego se llenarán desde el PDF.
COL_POLIZA_CERTF = "A"
COL_VIGENCIA_INICIO = "E"
COL_VIGENCIA_FIN = "F"
COL_FECHA_EMISION = "G"




DATE_COLUMNS = {COL_VIGENCIA_INICIO, COL_VIGENCIA_FIN, COL_FECHA_EMISION, COL_FECHA_PAGO}
DATE_NUMBER_FORMAT = "DD/MM/YYYY"


def convertir_fecha_excel(fecha: str | date | datetime | None) -> date | None:
    """
    Convierte fechas dd/mm/yyyy a fecha real de Excel.

    NetPolizas puede interpretar mal fechas guardadas como texto (por ejemplo,
    tomar solo el día y convertirlo a enero de 1900). Por eso Sanitas puede
    pedir que las fechas se guarden como fecha real de Excel, no texto.
    """
    if fecha is None:
        return None

    if isinstance(fecha, datetime):
        return fecha.date()

    if isinstance(fecha, date):
        return fecha

    fecha_texto = str(fecha).strip()
    if not fecha_texto:
        return None

    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(fecha_texto, formato).date()
        except ValueError:
            continue

    raise ValueError(f"Fecha inválida para Excel: {fecha}")


def asignar_fecha(ws, celda: str, valor: str | date | datetime | None, como_fecha_excel: bool = False) -> None:
    """
    Asigna una fecha a la celda.

    - como_fecha_excel=False: mantiene comportamiento anterior, escribiendo texto.
    - como_fecha_excel=True: escribe fecha real de Excel con formato DD/MM/YYYY.
    """
    if como_fecha_excel:
        ws[celda] = convertir_fecha_excel(valor)
        ws[celda].number_format = DATE_NUMBER_FORMAT
    else:
        ws[celda] = valor


def calcular_prima_total(prima_neta: float) -> float:
    """
    Calcula PRIMA_TOTAL con IGV para NetPolizas.

    PRIMA_TOTAL = PRIMA_NETA * 1.18, redondeado a 2 decimales.
    """
    return round(float(prima_neta) * 1.18, 2)


def obtener_output_path(prefix: str = "protecta_trama_generada") -> Path:
    """
    Genera una ruta de salida única para evitar PermissionError cuando
    el Excel anterior está abierto.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return OUTPUT_DIR / f"{prefix}_{timestamp}.xlsx"


def copiar_fila(ws, source_row: int, target_row: int) -> None:
    """
    Copia valores, fórmulas y estilos de una fila plantilla hacia otra fila.
    Mantiene formatos y estructura de la plantilla oficial de NetPolizas.
    """
    for cell in ws[source_row]:
        new_cell = ws.cell(row=target_row, column=cell.column)
        new_cell.value = cell.value

        if cell.has_style:
            new_cell.font = copy(cell.font)
            new_cell.fill = copy(cell.fill)
            new_cell.border = copy(cell.border)
            new_cell.alignment = copy(cell.alignment)
            new_cell.number_format = cell.number_format
            new_cell.protection = copy(cell.protection)

    ws.row_dimensions[target_row].height = ws.row_dimensions[source_row].height


def ajustar_formulas_de_fila(ws, row: int, source_row: int) -> None:
    """
    Ajusta las fórmulas copiadas desde la fila plantilla a la nueva fila.

    Usa Translator de openpyxl para evitar reemplazos inseguros como cambiar
    números que no son referencias de celda.
    """
    for cell in ws[row]:
        if isinstance(cell.value, str) and cell.value.startswith("="):
            origen = f"{cell.column_letter}{source_row}"
            destino = f"{cell.column_letter}{row}"
            cell.value = Translator(cell.value, origin=origen).translate_formula(destino)


def limpiar_filas_extra(ws) -> None:
    """
    Elimina filas antiguas debajo de la fila plantilla para evitar residuos.
    """
    if ws.max_row > TEMPLATE_ROW:
        ws.delete_rows(TEMPLATE_ROW + 1, ws.max_row - TEMPLATE_ROW)


def validar_encabezados(ws) -> None:
    """
    Valida encabezados críticos de la plantilla.
    Si alguien mueve columnas, el builder falla rápido y evita generar una trama incorrecta.
    """
    encabezados_esperados = {
        "A1": "POLIZA_CERTF",
        "B1": "AVISO_COB_NUM_PRIMERA_CUOTA",
        "E1": "AVISO_VIGENCIA_INICIO",
        "F1": "AVISO_VIGENCIA_FIN",
        "G1": "FECHA_EMISION",
        "K1": "PRIMA_TOTAL",
        "O1": "FECHA_PAGO",
    }

    errores = []

    for celda, esperado in encabezados_esperados.items():
        actual = ws[celda].value
        if actual != esperado:
            errores.append(f"{celda}: esperado '{esperado}', encontrado '{actual}'")

    if errores:
        detalle = " | ".join(errores)
        raise ValueError(f"La plantilla NetPolizas no tiene los encabezados esperados: {detalle}")


def limpiar_campos_pendientes_pdf(ws, row: int) -> None:
    """
    Limpia columnas que todavía no deben llenarse hasta implementar lectura PDF.
    """
    ws[f"{COL_POLIZA_CERTF}{row}"] = None
    ws[f"{COL_VIGENCIA_INICIO}{row}"] = None
    ws[f"{COL_VIGENCIA_FIN}{row}"] = None
    ws[f"{COL_FECHA_EMISION}{row}"] = None


def llenar_fila_protecta(
    ws,
    row: int,
    registro: ProtectaRecord,
    pdf_data: ProtectaPdfData | None = None,
    fechas_como_excel: bool = False,
):
    """
    Llena columnas de la trama NetPolizas para Protecta.

    Desde ProtectaRecord:
    B = AVISO_COB_NUM_PRIMERA_CUOTA
    K = PRIMA_TOTAL calculada desde prima_neta * 1.18
    O = FECHA_PAGO

    Desde ProtectaPdfData:
    A = POLIZA_CERTF
    E = AVISO_VIGENCIA_INICIO
    F = AVISO_VIGENCIA_FIN
    G = FECHA_EMISION
    """

    # La misma referencia usada por el workflow debe ser la que NetPólizas
    # recibe en la trama. Para NC conserva solo el correlativo numérico.
    aviso_excel = aviso_netpolizas_nota_credito(registro)
    ws[f"B{row}"] = str(aviso_excel)
    ws[f"K{row}"] = calcular_prima_total(registro.prima_neta)
    asignar_fecha(ws, f"O{row}", registro.fecha_pago, fechas_como_excel)

    if pdf_data:
        ws[f"A{row}"] = pdf_data.poliza_certf
        asignar_fecha(ws, f"E{row}", pdf_data.vigencia_inicio, fechas_como_excel)
        asignar_fecha(ws, f"F{row}", pdf_data.vigencia_fin, fechas_como_excel)
        asignar_fecha(ws, f"G{row}", pdf_data.fecha_emision, fechas_como_excel)
    else:
        ws[f"A{row}"] = None
        ws[f"E{row}"] = None
        ws[f"F{row}"] = None
        ws[f"G{row}"] = None

def marcar_devolucion(ws, row: int, registro) -> None:
    """Devolución (prima negativa) en la trama, para todas las compañías.

    En la carga por Excel la devolución va con el importe en negativo
    (ej. -139) y TIPO_DOC = DEVOLUCION. Se asegura que prima neta y prima
    total queden ambas en negativo y que el tipo diga DEVOLUCION, aunque
    otra regla de la compañía haya escrito ENDOSO o RENOVACION.
    """
    negativa = False
    prima_registro = getattr(registro, "prima_neta", None)
    if isinstance(prima_registro, (int, float)) and prima_registro < 0:
        negativa = True
    for columna in ("J", "K"):
        valor = ws[f"{columna}{row}"].value
        if isinstance(valor, (int, float)) and valor < 0:
            negativa = True
    if not negativa:
        return
    for columna in ("J", "K"):
        valor = ws[f"{columna}{row}"].value
        if isinstance(valor, (int, float)) and valor > 0:
            ws[f"{columna}{row}"] = -valor
    ws[f"C{row}"] = "DEVOLUCION"


def generar_excel_protecta(
    registros: list[ProtectaRecord],
    pdf_data_por_aviso: dict[str, ProtectaPdfData] | None = None,
    template_path: Path = TEMPLATE_PATH,
    output_path: Path | None = None,
    fechas_como_excel: bool = False,
    ajustar_fila: Callable | None = None,
) -> Path:
    """
    Genera la trama Protecta usando la plantilla oficial de NetPolizas como base.

    `ajustar_fila(ws, row, registro, pdf_data)` permite a otra compañía corregir
    columnas propias después de llenar la fila estándar.

    No crea un workbook desde cero. Copia la fila plantilla y rellena solo las columnas
    confirmadas para evitar afectar la compatibilidad con NetPolizas.
    """
    if not template_path.exists():
        raise FileNotFoundError(f"No existe la plantilla: {template_path}")

    if not registros:
        raise ValueError("No hay registros Protecta para generar Excel.")

    if output_path is None:
        output_path = obtener_output_path()

    output_path.parent.mkdir(parents=True, exist_ok=True)

    logger.info(f"Abriendo plantilla NetPolizas: {template_path}")

    wb = load_workbook(template_path)

    if SHEET_NAME not in wb.sheetnames:
        raise ValueError(f"La plantilla no contiene la hoja esperada: {SHEET_NAME}")

    ws = wb[SHEET_NAME]

    validar_encabezados(ws)
    limpiar_filas_extra(ws)

    pdf_data_por_aviso = pdf_data_por_aviso or {}
    
    # Primero se copian todas las filas desde la plantilla limpia; si se copiara
    # después de llenar la fila 2, las demás heredarían sus valores (ej. DEVOLUCION).
    for index in range(1, len(registros)):
        row = TEMPLATE_ROW + index
        copiar_fila(ws, TEMPLATE_ROW, row)
        ajustar_formulas_de_fila(ws, row, TEMPLATE_ROW)

    for index, registro in enumerate(registros, start=0):
        row = TEMPLATE_ROW + index

        pdf_data = pdf_data_por_aviso.get(registro.aviso_limpio)
        llenar_fila_protecta(ws, row, registro, pdf_data, fechas_como_excel=fechas_como_excel)
        if ajustar_fila is not None:
            ajustar_fila(ws, row, registro, pdf_data)
        marcar_devolucion(ws, row, registro)

    wb.save(output_path)

    logger.success(f"Excel Protecta generado: {output_path}")

    output_path = normalizar_excel_con_microsoft_excel(output_path)

    return output_path
