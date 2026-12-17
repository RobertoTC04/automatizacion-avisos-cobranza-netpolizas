from time import perf_counter
from app.core.logger import logger


def buscar_aviso_en_primas_y_abrir_pdf(page, aviso: str):
    logger.info(f"Buscando aviso dentro de Primas: {aviso}")

    perf_busqueda = perf_counter()
    page.get_by_role("textbox", name="Buscar").fill(aviso)
    page.keyboard.press("Enter")
    page.wait_for_load_state("networkidle")
    logger.info(f"[PERF] Aviso {aviso} - buscar dentro de Primas: {perf_counter() - perf_busqueda:.2f}s")

    perf_pdf = perf_counter()
    page.get_by_role("link", name=" Pdf").first.click()
    page.wait_for_load_state("networkidle")
    logger.info(f"[PERF] Aviso {aviso} - abrir vista PDF: {perf_counter() - perf_pdf:.2f}s")

    logger.success(f"Vista PDF abierta para aviso: {aviso}")