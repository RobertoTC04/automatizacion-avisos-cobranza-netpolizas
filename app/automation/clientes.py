import re
import unicodedata

from app.core.logger import logger


CLIENTES_URL = "https://netpolizas.com/admin/clientes"


def _normalizar_busqueda_cliente(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.upper().replace("&", " Y ")
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    return " ".join(text.split())


_SUFIJO_SOCIETARIO = re.compile(
    r"(\s+(S\s*A\s*C|S\s*A\s*A|S\s*A|S\s*R\s*L|E\s*I\s*R\s*L|SOCIEDAD ANONIMA CERRADA))+$"
)


def _candidatos_busqueda(value: str) -> list[str]:
    original = " ".join(str(value or "").split())
    normalized = _normalizar_busqueda_cliente(original)
    # El buscador del NET no encuentra "EMPRESA DEMO S.A.C." completo, pero sí "EMPRESA DEMO".
    sin_sufijo = _SUFIJO_SOCIETARIO.sub("", normalized).strip()
    candidates: list[str] = []
    for candidate in (original, normalized, sin_sufijo):
        if candidate and candidate not in candidates:
            candidates.append(candidate)
    return candidates


def _fila_cliente(page, value: str):
    rows = page.locator("table tbody tr")
    target = _normalizar_busqueda_cliente(value)
    core = _SUFIJO_SOCIETARIO.sub("", target).strip()
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    coincidencias_core = []

    for index in range(rows.count()):
        row = rows.nth(index)
        try:
            text = row.inner_text(timeout=1200)
        except Exception:
            continue
        normalized_row = _normalizar_busqueda_cliente(text)
        if digits and len(digits) >= 8 and digits in "".join(ch for ch in text if ch.isdigit()):
            return row
        if target and target in normalized_row:
            return row
        if core and core != target and core in normalized_row:
            coincidencias_core.append(row)

    # "EMPRESA DEMO SAC" en el NET vs "EMPRESA DEMO S.A.C." en la liquidación: se acepta
    # el nombre sin sufijo solo si hay un único cliente así, para no elegir uno equivocado.
    if len(coincidencias_core) == 1:
        return coincidencias_core[0]
    return None


def abrir_clientes(page):
    logger.info("Abriendo módulo Clientes...")
    page.goto(CLIENTES_URL)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1000)
    logger.success("Módulo Clientes abierto.")


def buscar_cliente(page, documento: str) -> bool:
    """Busca por RUC/DNI y, como respaldo, por nombre normalizado sin puntuación."""
    logger.info(f"Buscando cliente por documento/nombre: {documento}")
    abrir_clientes(page)
    search_input = page.locator('input[name="q"]').first

    for candidate in _candidatos_busqueda(documento):
        logger.info(f"Intento de búsqueda de cliente: {candidate}")
        search_input.fill(candidate)
        page.keyboard.press("Enter")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        row = _fila_cliente(page, documento)
        if row is not None:
            logger.success(
                f"Cliente encontrado usando búsqueda tolerante: original='{documento}' | consulta='{candidate}'"
            )
            return True

    logger.warning(f"No se encontró cliente con documento/nombre: {documento}")
    return False


def abrir_polizas_del_cliente(page, documento: str) -> bool:
    """Abre las pólizas desde la fila encontrada, tolerando puntos y signos del nombre."""
    logger.info(f"Abriendo pólizas del cliente con documento/nombre: {documento}")
    try:
        fila_cliente = _fila_cliente(page, documento)
        if fila_cliente is None:
            logger.warning(f"No se encontró fila del cliente: {documento}")
            return False

        links_directos = fila_cliente.locator('a[href*="/admin/polizas"]')
        if links_directos.count() > 0:
            links_directos.first.click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1500)
            if vista_polizas_cliente_abierta(page):
                logger.success("Vista de pólizas del cliente abierta desde link directo.")
                return True

        logger.info("Intentando abrir dropdown de acciones del cliente...")
        fila_cliente.hover()
        page.wait_for_timeout(500)
        botones = fila_cliente.locator("button")
        if botones.count() == 0:
            logger.warning("No se encontró botón de acciones en la fila del cliente.")
            return False

        boton_abierto = False
        for i in range(botones.count()):
            try:
                boton = botones.nth(i)
                texto = boton.inner_text(timeout=1000).strip()
                if "Acción" in texto or "Toggle" in texto or texto == "":
                    boton.hover()
                    page.wait_for_timeout(300)
                    boton.click()
                    page.wait_for_timeout(700)
                    boton_abierto = True
                    break
            except Exception:
                continue

        if not boton_abierto:
            logger.warning("No se pudo abrir el dropdown de acciones.")
            return False

        opciones_polizas = page.locator('a:visible[href*="/admin/polizas"]')
        for i in range(opciones_polizas.count()):
            try:
                opcion = opciones_polizas.nth(i)
                texto = opcion.inner_text(timeout=1000).strip()
                href = opcion.get_attribute("href") or ""
                if "anulada" in href.lower() or "reporte" in href.lower():
                    continue
                if "polizas" in href.lower():
                    logger.info(f"Clic en opción pólizas: texto='{texto}' href='{href}'")
                    opcion.click()
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(1500)
                    if vista_polizas_cliente_abierta(page):
                        logger.success("Vista de pólizas del cliente abierta desde dropdown.")
                        return True
            except Exception as error:
                logger.warning(f"No se pudo hacer clic en opción pólizas #{i}: {error}")
                continue

        logger.warning("No se encontró opción visible válida para Pólizas del cliente.")
        return False
    except Exception as error:
        logger.warning(f"No se pudo abrir pólizas del cliente: {error}")
        return False


def vista_polizas_cliente_abierta(page) -> bool:
    url = page.url.lower()
    if "/admin/polizas" not in url:
        logger.warning(f"No está en /admin/polizas. URL actual: {page.url}")
        return False
    if "parent_table=clientes" not in url and page.locator('input[name="parent_table"][value="clientes"]').count() == 0:
        logger.warning(f"No parece vista de pólizas relacionada a cliente. URL actual: {page.url}")
        return False
    if page.locator("#poliza_certf").count() == 0:
        logger.warning("No aparece input #poliza_certf en vista de pólizas.")
        return False
    return True
