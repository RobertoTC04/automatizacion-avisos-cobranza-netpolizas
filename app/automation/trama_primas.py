from time import perf_counter
from pathlib import Path

from app.automation.menu import abrir_polizas
from app.core.logger import logger


def abrir_trama_primas(page):
    """
    Abre la pantalla real de Trama Primas dentro del módulo Pólizas.

    NetPolizas no carga el formulario solo con ir a /admin/polizas.
    Primero se debe entrar al módulo Pólizas y luego presionar el botón/enlace
    'Trama Primas'.
    """
    logger.info("Abriendo módulo Pólizas para entrar a Trama Primas...")
    perf_abrir = perf_counter()

    abrir_polizas(page)

    logger.info("Buscando botón/enlace Trama Primas...")

    posibles_selectores = [
        page.get_by_role("link", name="Trama Primas"),
        page.get_by_role("button", name="Trama Primas"),
        page.get_by_text("Trama Primas", exact=False),
        page.locator("a").filter(has_text="Trama Primas"),
        page.locator("button").filter(has_text="Trama Primas"),
    ]

    ultimo_error = None

    for selector in posibles_selectores:
        try:
            if selector.count() > 0:
                selector.first.click()
                page.wait_for_load_state("networkidle")

                if page.locator('input[type="file"][name="import_file"]').count() > 0:
                    logger.info(f"[PERF] Abrir Trama Primas: {perf_counter() - perf_abrir:.2f}s")
                    logger.success("Pantalla de Trama Primas abierta correctamente.")
                    return

        except Exception as error:
            ultimo_error = error
            continue

    raise RuntimeError(
        "No se pudo abrir Trama Primas. "
        "No apareció el input import_file después de intentar hacer clic. "
        f"Último error: {ultimo_error}"
    )


def subir_excel_trama_primas(page, excel_path: str) -> str:
    excel = Path(excel_path)

    if not excel.exists():
        raise FileNotFoundError(f"No existe el Excel de trama: {excel}")

    logger.info(f"Subiendo Excel de Trama Primas: {excel.name}")
    perf_upload = perf_counter()

    input_file = page.locator('input[type="file"][name="import_file"]')

    if input_file.count() == 0:
        raise RuntimeError(
            "No se encontró el input de archivo import_file. "
            "Probablemente no se abrió correctamente la pantalla Trama Primas."
        )

    input_file.set_input_files(str(excel))

    page.locator('input[type="submit"][value="Procesar Archivo"]').click()

    page.wait_for_load_state("networkidle")

    resultado = obtener_resultado_trama_primas(page)
    logger.info(f"[PERF] Procesar Trama Primas: {perf_counter() - perf_upload:.2f}s")

    logger.info(f"Resultado Trama Primas: {resultado}")

    return resultado


def obtener_resultado_trama_primas(page) -> str:
    posibles_selectores = [
        ".alert",
        ".alert-success",
        ".alert-danger",
        ".alert-warning",
        ".content",
        "body",
    ]

    textos = []

    for selector in posibles_selectores:
        try:
            locator = page.locator(selector)

            if locator.count() > 0:
                texto = locator.first.inner_text(timeout=2000).strip()

                if texto:
                    textos.append(texto)

        except Exception:
            continue

    if not textos:
        return ""

    return max(textos, key=len)


def trama_primas_procesada_correctamente(resultado: str) -> bool:
    texto = resultado.lower()

    if "upss" in texto or "error" in texto or "errores" in texto:
        return False

    if "total de registros: 0" in texto:
        return False

    return (
        "hecho" in texto
        and "se procesaron con éxito" in texto
        and "total de registros:" in texto
    )