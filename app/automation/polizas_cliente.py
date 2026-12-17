from datetime import datetime

from app.core.logger import logger


COMPANIA_PROTECTA = "PROTECTA S.A. COMPAÑIA DE SEGUROS Y REASEGUROS"
RAMO_SCTR = "SCTR"
PRODUCTO_SCTR_PENSION = "PENSION | SCTR - Pensiones"


def buscar_poliza_cliente(page, poliza_certf: str) -> bool:
    """
    Busca una póliza/certificado dentro de la vista de pólizas del cliente.

    Usa el buscador general visible de la tabla:
        input[name="q"][placeholder="Buscar"]

    Retorna:
        True  -> póliza encontrada en tabla visible.
        False -> póliza no encontrada.
    """
    logger.info(f"Buscando póliza del cliente: {poliza_certf}")

    if not vista_polizas_cliente(page):
        logger.warning("No estamos en la vista correcta de pólizas del cliente.")
        return False

    buscador = page.locator('input[name="q"][placeholder="Buscar"]:visible').first

    if buscador.count() == 0:
        logger.warning("No se encontró el buscador general visible input[name='q'].")
        return False

    buscador.fill(poliza_certf)
    page.keyboard.press("Enter")

    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)

    if poliza_aparece_en_tabla(page, poliza_certf):
        logger.success(f"Póliza encontrada en tabla visible: {poliza_certf}")
        return True

    logger.warning(f"Póliza no encontrada en tabla visible: {poliza_certf}")
    return False


def poliza_aparece_en_tabla(page, poliza_certf: str) -> bool:
    """
    Evita falsos positivos por inputs hidden q=xxxx.
    Solo valida filas visibles de tabla.
    """
    filas_visibles = page.locator("table tbody tr:visible")

    for i in range(filas_visibles.count()):
        try:
            fila = filas_visibles.nth(i)
            texto = fila.inner_text(timeout=1000)

            if poliza_certf in texto:
                return True

        except Exception:
            continue

    return False


def vista_polizas_cliente(page) -> bool:
    url = page.url.lower()

    if "/admin/polizas" not in url:
        return False

    if page.locator("#poliza_certf").count() == 0:
        return False

    return True


def abrir_formulario_anadir_poliza(page) -> bool:
    """
    Abre el formulario Añadir Póliza desde la vista de pólizas del cliente.
    """
    logger.info("Abriendo formulario Añadir Póliza...")

    posibles = [
        page.locator('a:visible').filter(has_text="Añadir"),
        page.get_by_role("link", name="Añadir"),
        page.get_by_text("Añadir", exact=False),
    ]

    for locator in posibles:
        try:
            if locator.count() > 0:
                locator.first.click()
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(1500)

                if formulario_anadir_poliza_abierto(page):
                    logger.success("Formulario Añadir Póliza abierto.")
                    return True

        except Exception:
            continue

    logger.warning("No se pudo abrir formulario Añadir Póliza.")
    return False


def formulario_anadir_poliza_abierto(page) -> bool:
    if page.locator("#poliza_certf").count() == 0:
        return False

    if page.locator("#companias_id").count() == 0:
        return False

    if page.locator("#ramos_id").count() == 0:
        return False

    if page.locator("#ramos_productos_id").count() == 0:
        return False

    return True


def crear_poliza_protecta_sctr(page, registro, pdf_data) -> bool:
    """
    Crea póliza Protecta SCTR Pensión para un cliente ya abierto.

    Datos usados:
    - poliza_certf: desde PDF
    - compañía: Protecta
    - ramo: SCTR
    - producto: PENSION | SCTR - Pensiones
    - comisión compañía: registro.comision
    - vigencia inicio/fin y fecha emisión: desde PDF

    Retorna:
        True  -> póliza creada o guardada correctamente.
        False -> no se pudo crear.
    """
    logger.info(f"Creando póliza Protecta SCTR: {pdf_data.poliza_certf}")

    if not formulario_anadir_poliza_abierto(page):
        abierto = abrir_formulario_anadir_poliza(page)

        if not abierto:
            logger.warning("No se pudo abrir formulario para crear póliza.")
            return False

    try:
        page.locator("#poliza_certf").fill(str(pdf_data.poliza_certf))

        seleccionar_option_por_texto(
            page=page,
            selector="#companias_id",
            texto_objetivo=COMPANIA_PROTECTA,
            nombre_campo="Compañía",
        )

        page.wait_for_timeout(800)

        seleccionar_option_por_texto(
            page=page,
            selector="#ramos_id",
            texto_objetivo=RAMO_SCTR,
            nombre_campo="Ramo",
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1200)

        seleccionar_option_por_texto(
            page=page,
            selector="#ramos_productos_id",
            texto_objetivo=PRODUCTO_SCTR_PENSION,
            nombre_campo="Producto",
        )

        page.locator("#comision_compania").fill(str(registro.comision))

        page.locator("#vigencia_inicio").fill(convertir_fecha_input_date(pdf_data.vigencia_inicio))
        page.locator("#vigencia_fin").fill(convertir_fecha_input_date(pdf_data.vigencia_fin))
        page.locator("#fecha_emision").fill(convertir_fecha_input_date(pdf_data.fecha_emision))

        guardar = page.locator('input[type="submit"][value="Guardar"]').first

        if guardar.count() == 0:
            logger.warning("No se encontró botón Guardar.")
            return False

        guardar.click()

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2500)

        if hay_error_visible(page):
            logger.warning("NetPolizas mostró error después de guardar póliza.")
            return False

        logger.success(f"Póliza creada/guardada correctamente: {pdf_data.poliza_certf}")
        return True

    except Exception as error:
        logger.exception(f"Error creando póliza Protecta SCTR: {error}")
        return False


def seleccionar_option_por_texto(page, selector: str, texto_objetivo: str, nombre_campo: str):
    """
    Selecciona un option de un select comparando texto visible.

    Funciona aunque el value interno sea desconocido.
    """
    select = page.locator(selector).first

    if select.count() == 0:
        raise RuntimeError(f"No se encontró select de {nombre_campo}: {selector}")

    opciones = select.locator("option")

    if opciones.count() == 0:
        raise RuntimeError(f"El select {nombre_campo} no tiene opciones.")

    texto_objetivo_norm = normalizar_texto(texto_objetivo)

    mejor_value = None
    mejor_texto = None

    for i in range(opciones.count()):
        option = opciones.nth(i)
        texto = option.inner_text(timeout=1000).strip()
        value = option.get_attribute("value")

        texto_norm = normalizar_texto(texto)

        if not value:
            continue

        if texto_norm == texto_objetivo_norm:
            mejor_value = value
            mejor_texto = texto
            break

        if texto_objetivo_norm in texto_norm or texto_norm in texto_objetivo_norm:
            mejor_value = value
            mejor_texto = texto
            break

    if not mejor_value:
        opciones_texto = []

        for i in range(min(opciones.count(), 20)):
            try:
                opciones_texto.append(opciones.nth(i).inner_text(timeout=500).strip())
            except Exception:
                pass

        raise RuntimeError(
            f"No se encontró opción para {nombre_campo}: '{texto_objetivo}'. "
            f"Primeras opciones: {opciones_texto}"
        )

    logger.info(f"Seleccionando {nombre_campo}: {mejor_texto} ({mejor_value})")

    select.select_option(value=mejor_value)
    page.wait_for_timeout(500)


def convertir_fecha_input_date(fecha_ddmmyyyy: str) -> str:
    """
    Convierte dd/mm/yyyy a yyyy-mm-dd para input type=date.
    """
    fecha = datetime.strptime(fecha_ddmmyyyy, "%d/%m/%Y")
    return fecha.strftime("%Y-%m-%d")


def hay_error_visible(page) -> bool:
    texto = ""

    try:
        texto = page.locator("body").inner_text(timeout=3000).lower()
    except Exception:
        return False

    palabras_error = [
        "upss",
        "error",
        "obligatorio",
        "requerido",
        "required",
        "no se pudo",
        "campos contienen errores",
    ]

    return any(palabra in texto for palabra in palabras_error)


def normalizar_texto(texto: str) -> str:
    reemplazos = {
        "á": "a",
        "é": "e",
        "í": "i",
        "ó": "o",
        "ú": "u",
        "Á": "a",
        "É": "e",
        "Í": "i",
        "Ó": "o",
        "Ú": "u",
        "ñ": "n",
        "Ñ": "n",
    }

    limpio = texto.strip().lower()

    for origen, destino in reemplazos.items():
        limpio = limpio.replace(origen, destino)

    limpio = " ".join(limpio.split())
    return limpio