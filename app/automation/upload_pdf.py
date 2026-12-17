from time import perf_counter
from pathlib import Path

from app.core.logger import logger


MENSAJE_PDF_DUPLICADO = "El nombre del archivo ya esta registrado"


def pdf_duplicado_despues_de_guardar(page) -> bool:
    """
    Verifica si NetPolizas mostró el mensaje de PDF duplicado
    después de intentar guardar el archivo.
    """
    try:
        mensaje = page.get_by_text(MENSAJE_PDF_DUPLICADO, exact=False)
        return mensaje.count() > 0

    except Exception:
        return False


def subir_pdf_aviso(page, pdf_path: str) -> bool:
    """
    Intenta subir el PDF del aviso.

    Retorna:
        True  -> PDF subido correctamente.
        False -> NetPolizas indicó que el archivo ya estaba registrado.
    """
    pdf = Path(pdf_path)

    if not pdf.exists():
        raise FileNotFoundError(f"No existe el PDF: {pdf}")

    logger.info(f"Subiendo PDF: {pdf.name}")
    perf_total = perf_counter()

    page.get_by_role("link", name=" Añadir").click()
    page.wait_for_load_state("networkidle")

    page.get_by_role("button", name="Choose File").set_input_files(str(pdf))
    page.get_by_role("button", name="Guardar", exact=True).click()
    page.wait_for_load_state("networkidle")
    logger.info(f"[PERF] Upload PDF {pdf.name}: {perf_counter() - perf_total:.2f}s")

    if pdf_duplicado_despues_de_guardar(page):
        logger.warning(
            f"PDF duplicado en NetPolizas: {pdf.name}. "
            "No se registró nuevamente."
        )
        return False

    logger.success(f"PDF subido correctamente: {pdf.name}")
    return True


def subir_pdf_aviso_si_no_existe(page, pdf_path: str) -> bool:
    """
    Sube el PDF y controla el caso en que NetPolizas rechace
    el archivo porque ya existe con el mismo nombre.

    Retorna:
        True  -> PDF subido correctamente.
        False -> PDF ya estaba registrado.
    """
    return subir_pdf_aviso(page, pdf_path)