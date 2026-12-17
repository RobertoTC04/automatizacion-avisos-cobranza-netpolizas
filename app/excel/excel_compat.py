from pathlib import Path

from app.core.logger import logger


def normalizar_excel_con_microsoft_excel(excel_path: str | Path) -> Path:
    """
    Abre el archivo con Microsoft Excel real, fuerza recálculo y lo guarda.

    Esto ayuda cuando sistemas externos como NetPolizas no leen correctamente
    archivos XLSX generados directamente por librerías como openpyxl.
    """
    excel_path = Path(excel_path).resolve()

    if not excel_path.exists():
        raise FileNotFoundError(f"No existe el Excel a normalizar: {excel_path}")

    logger.info(f"Normalizando Excel con Microsoft Excel: {excel_path}")

    try:
        import win32com.client
    except ImportError as error:
        raise ImportError(
            "No se encontró pywin32. Instala con: pip install pywin32"
        ) from error

    excel = None
    workbook = None

    try:
        excel = win32com.client.DispatchEx("Excel.Application")
        excel.Visible = False
        excel.DisplayAlerts = False

        workbook = excel.Workbooks.Open(str(excel_path))

        # Fuerza recálculo completo.
        excel.CalculateFullRebuild()

        # Guarda como XLSX estándar.
        workbook.SaveAs(
            str(excel_path),
            FileFormat=51,  # 51 = .xlsx
        )

        logger.success(f"Excel normalizado correctamente: {excel_path}")

        return excel_path

    finally:
        if workbook is not None:
            workbook.Close(SaveChanges=True)

        if excel is not None:
            excel.Quit()