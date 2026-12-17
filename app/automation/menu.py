from time import perf_counter
from app.core.logger import logger


POLIZAS_URL = "https://netpolizas.com/admin/polizas"


def _estamos_en_polizas(page) -> bool:
    """
    Valida de forma simple que estamos en el módulo principal de Pólizas.
    Evita depender de textos del menú, porque NetPolizas tiene varios links
    que contienen la palabra Polizas: POLIZAS, Polizas Anuladas, Reporte, etc.
    """
    return "/admin/polizas" in page.url.lower() and "polizas_anuladas" not in page.url.lower()


def abrir_polizas(page):
    """
    Abre el módulo principal de Pólizas.

    Antes se hacía click con:
        page.get_by_role("link", name="Polizas").click()

    Pero NetPolizas puede resolver ese locator a varios elementos:
        - Polizas
        - POLIZAS
        - Polizas Anuladas
        - Reporte Polizas Anuladas

    Por eso ahora primero usa navegación directa a /admin/polizas, que es más
    estable. Si por algún motivo falla, intenta hacer click solo en links cuyo
    href sea exactamente /admin/polizas.
    """
    logger.info("Abriendo módulo Pólizas...")
    perf_total = perf_counter()

    # Opción más estable: ir directo al módulo. La sesión ya está iniciada.
    try:
        page.goto(POLIZAS_URL, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(1000)

        if _estamos_en_polizas(page):
            logger.info(f"[PERF] Abrir módulo Pólizas: {perf_counter() - perf_total:.2f}s")
            logger.success("Módulo Pólizas abierto.")
            return

    except Exception as error:
        logger.warning(f"No se pudo abrir Pólizas por URL directa: {error}")

    # Fallback: abrir menú y hacer click en el link exacto de Pólizas.
    try:
        toggle = page.get_by_role("button", name="Toggle navigation")
        if toggle.count() > 0:
            toggle.first.click()
            page.wait_for_timeout(500)
    except Exception:
        pass

    posibles_links = [
        page.locator('a[href="https://netpolizas.com/admin/polizas"]:visible'),
        page.locator('a[href$="/admin/polizas"]:visible'),
    ]

    ultimo_error = None

    for link in posibles_links:
        try:
            if link.count() > 0:
                link.first.click()
                page.wait_for_load_state("networkidle")

                if _estamos_en_polizas(page):
                    logger.info(f"[PERF] Abrir módulo Pólizas: {perf_counter() - perf_total:.2f}s")
                    logger.success("Módulo Pólizas abierto.")
                    return

        except Exception as error:
            ultimo_error = error
            continue

    raise RuntimeError(
        "No se pudo abrir el módulo Pólizas. "
        "Se evitó get_by_role('link', name='Polizas') porque es ambiguo en NetPolizas. "
        f"Último error: {ultimo_error}"
    )
