from datetime import datetime

from app.core.logger import logger


COMPANIA_PROTECTA = "PROTECTA S.A. COMPAÑIA DE SEGUROS Y REASEGUROS"
COMPANIA_SANITAS = "SANITAS EPS"
COMPANIA_PACIFICO_SEGUROS = "PACÍFICO COMPAÑÍA DE SEGUROS Y REASEGUROS"
COMPANIA_PACIFICO_EPS = "PACIFICO EPS"
COMPANIA_RIMAC_SEGUROS = "RIMAC SEGUROS Y REASEGUROS"
COMPANIA_RIMAC_EPS = "RIMAC EPS"
RAMO_SCTR = "SCTR"
RAMO_VIDA_LEY = "VIDA - LEY"
PRODUCTO_SCTR_PENSION = "PENSION | SCTR - Pensiones"
PRODUCTO_SCTR_SALUD = "SALUD"
PRODUCTO_RED_MEDICA = "RED MEDICA"
PRODUCTO_PLAN_PLUS = "PLAN PLUS"
PRODUCTO_VIDA_LEY_EMPLEADOS = "EMPLEADOS"
PRODUCTO_VIDA_LEY_EMPLEADOS_OBREROS = "EMPLEADOS / OBREROS"
PRODUCTO_VIDA_LEY_OBREROS = "OBREROS"


def crear_poliza_protecta_sctr(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    """
    Crea una póliza Protecta SCTR Pensión desde el formulario Añadir Póliza.

    Precondición:
        La página ya debe estar en el formulario de Añadir Póliza del cliente.

    Retorna:
        True  -> póliza guardada sin errores visibles.
        False -> no se pudo guardar.
    """
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf
    moneda_pdf = getattr(pdf_data, "moneda", None)
    moneda = moneda_pdf or "S/."

    logger.info(f"Creando póliza Protecta SCTR: {poliza_certf} | moneda={moneda}")
    if not moneda_pdf:
        logger.info("PDF Protecta sin moneda explícita: se aplicará S/. por regla de negocio.")

    if not formulario_crear_poliza_abierto(page):
        logger.warning("No estamos en el formulario de creación de póliza.")
        return False

    try:
        llenar_input(page, "#poliza_certf", poliza_certf, "Póliza/Certificado")

        seleccionar_campo_netpolizas(
            page=page,
            select_id="companias_id",
            texto_objetivo=COMPANIA_PROTECTA,
            nombre_campo="Compañía",
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_id",
            texto_objetivo=RAMO_SCTR,
            nombre_campo="Ramo",
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_productos_id",
            texto_objetivo=PRODUCTO_SCTR_PENSION,
            nombre_campo="Producto",
            textos_alternativos=[
                "PENSION | SCTR - Pensiones",
                "SCTR - Pensiones",
                "Pensiones",
                "PENSION",
            ],
        )
        _seleccionar_moneda_poliza(page, moneda)

        # Sin liquidación (entrada "PDF de avisos") no hay %: se deja el que
        # NetPolizas pone solo al elegir ramo y producto.
        if registro.comision is not None:
            llenar_input(page, "#comision_compania", str(registro.comision), "% Comisión Compañía")
        else:
            logger.info("Sin % de comisión (sin liquidación): se conserva el que puso NetPolizas.")

        seleccionar_tipo_vigencia(page, pdf_data.vigencia_inicio, pdf_data.vigencia_fin)

        llenar_fecha_netpolizas(page, "#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio")

        llenar_fecha_netpolizas(page, "#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin")

        llenar_fecha_netpolizas(page, "#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión")

        logger.info("Campos de creación de póliza llenados correctamente.")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first

        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar.")
            return False

        guardar.click()

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            logger.warning("NetPolizas mostró error después de guardar la póliza.")
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza guardada correctamente: {poliza_certf}")
        return True

    except Exception as error:
        logger.exception(f"Error creando póliza Protecta SCTR: {error}")
        imprimir_mensajes_visibles(page)
        return False


def crear_poliza_sanitas_sctr_salud(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    """
    Crea una póliza Sanitas SCTR Salud desde el formulario Añadir Póliza.

    Precondición:
        La página ya debe estar en el formulario de Añadir Póliza del cliente.

    Retorna:
        True  -> póliza guardada sin errores visibles.
        False -> no se pudo guardar.
    """
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf
    moneda_pdf = getattr(pdf_data, "moneda", None)
    moneda = moneda_pdf or "S/."

    logger.info(f"Creando póliza Sanitas SCTR Salud: {poliza_certf} | moneda={moneda}")
    if not moneda_pdf:
        logger.info("PDF Sanitas sin moneda explícita: se aplicará S/. por regla de negocio.")

    if not formulario_crear_poliza_abierto(page):
        logger.warning("No estamos en el formulario de creación de póliza.")
        return False

    try:
        llenar_input(page, "#poliza_certf", poliza_certf, "Póliza/Certificado")

        seleccionar_campo_netpolizas(
            page=page,
            select_id="companias_id",
            texto_objetivo=COMPANIA_SANITAS,
            nombre_campo="Compañía",
            textos_alternativos=[
                "SANITAS EPS",
                "SANITAS PERU S.A. - EPS",
                "SANITAS PERÚ S.A. - EPS",
                "SANITAS PERU",
                "SANITAS PERÚ",
                "SANITAS",
            ],
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_id",
            texto_objetivo=pdf_data.ramo or RAMO_SCTR,
            nombre_campo="Ramo",
            textos_alternativos=[RAMO_SCTR],
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_productos_id",
            texto_objetivo=pdf_data.producto or PRODUCTO_SCTR_SALUD,
            nombre_campo="Producto",
            textos_alternativos=[
                "SALUD",
                "SCTR Salud",
                "SCTR - Salud",
                "SALUD | SCTR - Salud",
                "SCTR SALUD",
            ],
        )

        _seleccionar_moneda_poliza(page, moneda)

        # Sin liquidación (entrada "PDF de avisos") no hay %: se deja el que
        # NetPolizas pone solo al elegir ramo y producto.
        if registro.comision is not None:
            llenar_input(page, "#comision_compania", str(registro.comision), "% Comisión Compañía")
        else:
            logger.info("Sin % de comisión (sin liquidación): se conserva el que puso NetPolizas.")

        seleccionar_tipo_vigencia(page, pdf_data.vigencia_inicio, pdf_data.vigencia_fin)

        llenar_fecha_netpolizas(page, "#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio")

        llenar_fecha_netpolizas(page, "#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin")

        llenar_fecha_netpolizas(page, "#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión")

        logger.info("Campos de creación de póliza Sanitas llenados correctamente.")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first

        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar.")
            return False

        guardar.click()

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            logger.warning("NetPolizas mostró error después de guardar la póliza Sanitas.")
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza Sanitas guardada correctamente: {poliza_certf}")
        return True

    except Exception as error:
        logger.exception(f"Error creando póliza Sanitas SCTR Salud: {error}")
        imprimir_mensajes_visibles(page)
        return False



def crear_poliza_pacifico(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    """
    Crea una póliza Pacífico desde el formulario Añadir Póliza.

    Precondición:
        La página ya debe estar en el formulario de Añadir Póliza del cliente.

    Importante:
        - Compañía, ramo y producto NO se escriben en la Trama Primas.
        - Solo se usan aquí si el aviso no aparece y se necesita crear póliza.
        - Si ramo/producto no están completos, retorna False para evitar crear mal.
    """
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf
    compania = pdf_data.compania or getattr(registro, "compania", None)
    ramo = pdf_data.ramo or getattr(registro, "ramo", None)
    producto = pdf_data.producto or getattr(registro, "producto", None)
    moneda = getattr(pdf_data, "moneda", None)

    logger.info(
        "Creando póliza Pacífico: "
        f"poliza={poliza_certf} | compania={compania} | ramo={ramo} | producto={producto} | moneda={moneda}"
    )

    # Ramo/producto desconocidos (ej. VM12 sin PDF): si hay pantalla, se eligen
    # de la lista de NetPolizas durante la creación.
    from app.application.confirmaciones import hay_pantalla
    from app.automation.elegir_ramo_producto import pedir_ramo_o_producto

    elegir_en_pantalla = (not ramo or not producto) and hay_pantalla()
    if not compania or not moneda or ((not ramo or not producto) and not elegir_en_pantalla):
        logger.warning(
            "Datos incompletos para crear póliza Pacífico. "
            f"compania={compania} | ramo={ramo} | producto={producto} | moneda={moneda}"
        )
        return False

    if not formulario_crear_poliza_abierto(page):
        logger.warning("No estamos en el formulario de creación de póliza.")
        return False

    pista = " / ".join(
        str(valor) for valor in (
            getattr(registro, "prod", None),
            getattr(registro, "ram", None),
            getattr(registro, "concepto", None) or getattr(pdf_data, "concepto", None),
        ) if valor
    ) or None
    datos_pregunta = {
        "aviso": registro.aviso_limpio,
        "poliza": poliza_certf,
        "cliente": pdf_data.cliente or getattr(registro, "cliente", None),
        "compania": compania,
        "pista": pista,
    }

    try:
        llenar_input(page, "#poliza_certf", poliza_certf, "Póliza/Certificado")

        seleccionar_campo_netpolizas(
            page=page,
            select_id="companias_id",
            texto_objetivo=compania,
            nombre_campo="Compañía",
            textos_alternativos=_alternativas_compania_pacifico(compania),
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        if not ramo:
            ramo = pedir_ramo_o_producto(page, campo="ramo", ramo=None, **datos_pregunta)
            if not ramo:
                return False
            pdf_data.ramo = ramo

        try:
            seleccionar_campo_netpolizas(
                page=page,
                select_id="ramos_id",
                texto_objetivo=ramo,
                nombre_campo="Ramo",
                textos_alternativos=_alternativas_ramo_pacifico(ramo),
            )
        except RuntimeError:
            # La regla dio un ramo que no está en la lista del NET: se pregunta.
            if not hay_pantalla():
                raise
            logger.warning(f"El ramo '{ramo}' no está en NetPolizas; se pregunta en pantalla.")
            ramo = pedir_ramo_o_producto(page, campo="ramo", ramo=None, **datos_pregunta)
            if not ramo:
                return False
            pdf_data.ramo = ramo
            producto = None
            seleccionar_campo_netpolizas(page=page, select_id="ramos_id", texto_objetivo=ramo, nombre_campo="Ramo")

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        if not producto:
            producto = pedir_ramo_o_producto(page, campo="producto", ramo=ramo, **datos_pregunta)
            if not producto:
                return False
            pdf_data.producto = producto

        try:
            seleccionar_campo_netpolizas(
                page=page,
                select_id="ramos_productos_id",
                texto_objetivo=producto,
                nombre_campo="Producto",
                textos_alternativos=_alternativas_producto_pacifico(producto),
            )
        except RuntimeError:
            if not hay_pantalla():
                raise
            logger.warning(f"El producto '{producto}' no está en NetPolizas para {ramo}; se pregunta en pantalla.")
            producto = pedir_ramo_o_producto(page, campo="producto", ramo=ramo, **datos_pregunta)
            if not producto:
                return False
            pdf_data.producto = producto
            seleccionar_campo_netpolizas(
                page=page, select_id="ramos_productos_id", texto_objetivo=producto, nombre_campo="Producto"
            )

        _seleccionar_moneda_poliza(page, moneda)

        # Sin liquidación ("PDF de avisos") no hay %: queda el que pone NetPolizas.
        if registro.comision is not None:
            llenar_input(page, "#comision_compania", str(registro.comision), "% Comisión Compañía")

        seleccionar_tipo_vigencia(page, pdf_data.vigencia_inicio, pdf_data.vigencia_fin)

        llenar_fecha_netpolizas(page, "#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio")

        llenar_fecha_netpolizas(page, "#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin")

        llenar_fecha_netpolizas(page, "#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión")

        logger.info("Campos de creación de póliza Pacífico llenados correctamente.")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first

        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar.")
            return False

        guardar.click()

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            logger.warning("NetPolizas mostró error después de guardar la póliza Pacífico.")
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza Pacífico guardada correctamente: {poliza_certf}")
        return True

    except Exception as error:
        logger.exception(f"Error creando póliza Pacífico: {error}")
        imprimir_mensajes_visibles(page)
        return False


def _alternativas_compania_pacifico(compania: str) -> list[str]:
    compania_norm = normalizar_texto(compania)

    if "eps" in compania_norm:
        return [
            "PACIFICO EPS",
            "PACÍFICO EPS",
            "PACIFICO S.A. ENTIDAD PRESTADORA DE SALUD",
            "PACIFICO S.A. Entidad Prestadora de Salud",
            "PACIFICO ENTIDAD PRESTADORA DE SALUD",
            "PACIFICO",
        ]

    return [
        "PACÍFICO COMPAÑÍA DE SEGUROS Y REASEGUROS",
        "PACIFICO COMPAÑIA DE SEGUROS Y REASEGUROS",
        "PACIFICO COMPAÑÍA DE SEGUROS Y REASEGUROS",
        "PACÍFICO COMPAÑIA DE SEGUROS Y REASEGUROS",
        "PACIFICO SEGUROS",
        "PACÍFICO SEGUROS",
        "PACIFICO",
    ]


def _alternativas_ramo_pacifico(ramo: str) -> list[str]:
    ramo_norm = normalizar_texto(ramo)

    if ramo_norm == normalizar_texto(RAMO_VIDA_LEY):
        return ["VIDA - LEY", "VIDA LEY", "VIDA-LEY"]

    if ramo_norm == normalizar_texto(RAMO_SCTR):
        return ["SCTR"]

    if "asistencia medica" in ramo_norm or "salud" in ramo_norm:
        return [
            "ASISTENCIA MEDICA FAMILIAR | SALUD",
            "ASISTENCIA MÉDICA FAMILIAR | SALUD",
            "ASISTENCIA MEDICA FAMILIAR",
            "SALUD",
        ]

    return [ramo]


def _alternativas_producto_pacifico(producto: str) -> list[str]:
    producto_norm = normalizar_texto(producto)

    if producto_norm == normalizar_texto(PRODUCTO_VIDA_LEY_EMPLEADOS):
        return ["EMPLEADOS"]

    if producto_norm == normalizar_texto(PRODUCTO_VIDA_LEY_OBREROS):
        return ["OBREROS"]

    if producto_norm == normalizar_texto(PRODUCTO_VIDA_LEY_EMPLEADOS_OBREROS):
        return [
            "EMPLEADOS / OBREROS",
            "EMPLEADOS/OBREROS",
            "EMPLEADOS - OBREROS",
            "EMPLEADOS Y OBREROS",
        ]

    if producto_norm == normalizar_texto(PRODUCTO_SCTR_PENSION):
        return [
            "PENSION | SCTR - Pensiones",
            "SCTR - Pensiones",
            "Pensiones",
            "PENSION",
        ]

    if producto_norm == normalizar_texto(PRODUCTO_SCTR_SALUD):
        return ["SALUD", "SCTR Salud", "SCTR - Salud", "SCTR SALUD"]

    if "red preferente" in producto_norm:
        return ["RED PREFERENTE"]

    if "multisalud" in producto_norm:
        return ["MULTISALUD", "MULTI SALUD"]

    if "salud esencial" in producto_norm:
        return ["SALUD ESENCIAL"]

    return [producto]



def crear_poliza_rimac(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    """
    Crea una póliza Rímac desde el formulario Añadir Póliza.

    Importante:
    - Compañía, ramo y producto NO se escriben en la Trama Primas.
    - Solo se usan aquí si el aviso no aparece y se necesita crear póliza.
    - Si ramo/producto no están completos, retorna False para evitar crear mal.
    """
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf
    compania = pdf_data.compania or getattr(registro, "compania", None)
    ramo = pdf_data.ramo or getattr(registro, "ramo", None)
    producto = pdf_data.producto or getattr(registro, "producto", None)
    moneda = getattr(pdf_data, "moneda", None)

    logger.info(
        "Creando póliza Rímac: "
        f"poliza={poliza_certf} | compania={compania} | ramo={ramo} | producto={producto} | moneda={moneda}"
    )

    if not compania or not ramo or not producto or not moneda:
        logger.warning(
            "Datos incompletos para crear póliza Rímac. "
            f"compania={compania} | ramo={ramo} | producto={producto} | moneda={moneda}"
        )
        return False

    if not formulario_crear_poliza_abierto(page):
        logger.warning("No estamos en el formulario de creación de póliza.")
        return False

    try:
        llenar_input(page, "#poliza_certf", poliza_certf, "Póliza/Certificado")

        seleccionar_campo_netpolizas(
            page=page,
            select_id="companias_id",
            texto_objetivo=compania,
            nombre_campo="Compañía",
            textos_alternativos=_alternativas_compania_rimac(compania),
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_id",
            texto_objetivo=ramo,
            nombre_campo="Ramo",
            textos_alternativos=_alternativas_ramo_rimac(ramo),
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_productos_id",
            texto_objetivo=producto,
            nombre_campo="Producto",
            textos_alternativos=_alternativas_producto_rimac(producto),
        )

        _seleccionar_moneda_poliza(page, moneda)

        # Sin liquidación ("PDF de avisos") no hay %: queda el que pone NetPolizas.
        if registro.comision is not None:
            llenar_input(page, "#comision_compania", str(registro.comision), "% Comisión Compañía")
        llenar_fecha_netpolizas(page, "#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio")
        llenar_fecha_netpolizas(page, "#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin")
        llenar_fecha_netpolizas(page, "#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión")

        logger.info("Campos de creación de póliza Rímac llenados correctamente.")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first
        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar.")
            return False

        guardar.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            logger.warning("NetPolizas mostró error después de guardar la póliza Rímac.")
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza Rímac guardada correctamente: {poliza_certf}")
        return True

    except Exception as error:
        logger.exception(f"Error creando póliza Rímac: {error}")
        imprimir_mensajes_visibles(page)
        return False


def _alternativas_compania_rimac(compania: str) -> list[str]:
    compania_norm = normalizar_texto(compania)

    if "eps" in compania_norm:
        return [
            "RIMAC EPS",
            "RÍMAC EPS",
            "RIMAC S.A. ENTIDAD PRESTADORA DE SALUD",
            "RIMAC ENTIDAD PRESTADORA DE SALUD",
            "RIMAC",
            "RÍMAC",
        ]

    return [
        "RIMAC SEGUROS Y REASEGUROS",
        "RÍMAC SEGUROS Y REASEGUROS",
        "RIMAC SEGUROS",
        "RÍMAC SEGUROS",
        "RIMAC",
        "RÍMAC",
    ]


def _alternativas_ramo_rimac(ramo: str) -> list[str]:
    ramo_norm = normalizar_texto(ramo)

    if ramo_norm == normalizar_texto(RAMO_VIDA_LEY):
        return ["VIDA - LEY", "VIDA LEY", "VIDA-LEY"]

    if ramo_norm == normalizar_texto(RAMO_SCTR):
        return ["SCTR"]

    if ramo_norm == normalizar_texto("SALUD EPS"):
        return ["SALUD EPS", "SALUD - EPS", "EPS"]

    if "asistencia medica" in ramo_norm or "salud" in ramo_norm:
        return [
            "ASISTENCIA MEDICA FAMILIAR | SALUD",
            "ASISTENCIA MÉDICA FAMILIAR | SALUD",
            "ASISTENCIA MEDICA FAMILIAR",
            "SALUD",
        ]

    return [ramo]


def _alternativas_producto_rimac(producto: str) -> list[str]:
    producto_norm = normalizar_texto(producto)

    if producto_norm == normalizar_texto(PRODUCTO_VIDA_LEY_EMPLEADOS):
        return ["EMPLEADOS"]

    if producto_norm == normalizar_texto(PRODUCTO_VIDA_LEY_OBREROS):
        return ["OBREROS"]

    if producto_norm == normalizar_texto(PRODUCTO_VIDA_LEY_EMPLEADOS_OBREROS):
        return [
            "EMPLEADOS / OBREROS",
            "EMPLEADOS/OBREROS",
            "EMPLEADOS - OBREROS",
            "EMPLEADOS Y OBREROS",
        ]

    if producto_norm == normalizar_texto(PRODUCTO_SCTR_PENSION):
        return ["PENSION | SCTR - Pensiones", "SCTR - Pensiones", "Pensiones", "PENSION"]

    if producto_norm == normalizar_texto(PRODUCTO_SCTR_SALUD):
        return ["SALUD", "SCTR Salud", "SCTR - Salud", "SCTR SALUD"]

    if producto_norm == normalizar_texto(PRODUCTO_RED_MEDICA):
        return ["RED MEDICA", "RED MÉDICA", "SALUD RED MEDICA", "SALUD RED MÉDICA"]

    if producto_norm == normalizar_texto(PRODUCTO_PLAN_PLUS):
        return ["PLAN PLUS", "PLUS"]

    return [producto]

def formulario_crear_poliza_abierto(page) -> bool:
    campos_requeridos = [
        "#poliza_certf",
        "#companias_id",
        "#ramos_id",
        "#ramos_productos_id",
        "#comision_compania",
        "#vigencia_inicio",
        "#vigencia_fin",
        "#fecha_emision",
    ]

    for campo in campos_requeridos:
        if page.locator(campo).count() == 0:
            logger.warning(f"No aparece campo requerido: {campo}")
            return False

    return True


def llenar_input(page, selector: str, valor: str, nombre_campo: str):
    campo = page.locator(selector).first

    if campo.count() == 0:
        raise RuntimeError(f"No se encontró campo {nombre_campo}: {selector}")

    logger.info(f"Llenando {nombre_campo}: {valor}")
    campo.fill(str(valor))
    page.wait_for_timeout(300)


def seleccionar_campo_netpolizas(
    page,
    select_id: str,
    texto_objetivo: str,
    nombre_campo: str,
    textos_alternativos: list[str] | None = None,
):
    """
    Selecciona campos de NetPolizas soportando:
    - select HTML normal
    - select2 / dropdown visual
    """
    textos = [texto_objetivo]

    if textos_alternativos:
        textos.extend(textos_alternativos)

    selector = f"#{select_id}"

    if page.locator(selector).count() == 0:
        raise RuntimeError(f"No se encontró el campo {nombre_campo}: {selector}")

    for texto in textos:
        if seleccionar_option_nativo_por_texto(page, selector, texto, nombre_campo):
            return

    for texto in textos:
        if seleccionar_select2_por_texto(page, select_id, texto, nombre_campo):
            return

    opciones = obtener_opciones_select(page, selector)

    raise RuntimeError(
        f"No se pudo seleccionar {nombre_campo}: '{texto_objetivo}'. "
        f"Opciones detectadas: {opciones[:50]}"
    )


def seleccionar_option_nativo_por_texto(page, selector: str, texto_objetivo: str, nombre_campo: str) -> bool:
    select = page.locator(selector).first
    opciones = select.locator("option")

    if opciones.count() == 0:
        logger.warning(f"{nombre_campo}: select sin opciones nativas.")
        return False

    texto_objetivo_norm = normalizar_texto(texto_objetivo)

    candidatas: list[tuple[str, str]] = []
    for i in range(opciones.count()):
        try:
            option = opciones.nth(i)
            texto = option.inner_text(timeout=700).strip()
            value = option.get_attribute("value")
            if value:
                candidatas.append((texto, value))
        except Exception:
            continue

    # Primero la opción idéntica: "EMPLEADOS" no debe ganarle a
    # "EMPLEADOS / OBREROS" solo por estar antes en la lista.
    elegida = next(
        ((texto, value) for texto, value in candidatas if normalizar_texto(texto) == texto_objetivo_norm),
        None,
    ) or next(
        (
            (texto, value)
            for texto, value in candidatas
            if texto_objetivo_norm in normalizar_texto(texto)
            or normalizar_texto(texto) in texto_objetivo_norm
        ),
        None,
    )
    if elegida is None:
        return False

    try:
        texto, value = elegida
        logger.info(f"Seleccionando {nombre_campo}: {texto} | value={value}")
        select.select_option(value=value)
        page.wait_for_timeout(700)
        return True
    except Exception:
        return False


def seleccionar_select2_por_texto(page, select_id: str, texto_objetivo: str, nombre_campo: str) -> bool:
    contenedor = page.locator(f"#select2-{select_id}-container")

    if contenedor.count() == 0:
        logger.warning(f"{nombre_campo}: no se encontró contenedor select2.")
        return False

    try:
        logger.info(f"Intentando seleccionar {nombre_campo} con select2: {texto_objetivo}")

        contenedor.click()
        page.wait_for_timeout(500)

        search = page.locator(".select2-search__field:visible").first

        if search.count() > 0:
            search.fill(texto_objetivo)
            page.wait_for_timeout(800)

        opciones = page.locator(".select2-results__option:visible")
        texto_objetivo_norm = normalizar_texto(texto_objetivo)

        textos = [opciones.nth(i).inner_text(timeout=700).strip() for i in range(opciones.count())]
        normalizados = [normalizar_texto(texto) for texto in textos]
        # Primero la opción idéntica; luego la que contiene el texto.
        indice = next((i for i, n in enumerate(normalizados) if n == texto_objetivo_norm), None)
        if indice is None:
            indice = next(
                (
                    i for i, n in enumerate(normalizados)
                    if n and (texto_objetivo_norm in n or n in texto_objetivo_norm)
                ),
                None,
            )
        if indice is not None:
            logger.info(f"Seleccionando {nombre_campo} con select2: {textos[indice]}")
            opciones.nth(indice).click()
            page.wait_for_timeout(800)
            return True

        page.keyboard.press("Escape")
        return False

    except Exception as error:
        logger.warning(f"No se pudo seleccionar {nombre_campo} con select2: {error}")
        return False


def obtener_opciones_select(page, selector: str) -> list[str]:
    opciones_texto = []

    try:
        opciones = page.locator(selector).locator("option")

        for i in range(opciones.count()):
            try:
                option = opciones.nth(i)
                texto = option.inner_text(timeout=500).strip()
                value = option.get_attribute("value")
                opciones_texto.append(f"{texto} | value={value}")
            except Exception:
                continue

    except Exception:
        pass

    return opciones_texto


def tipo_vigencia_por_fechas(vigencia_inicio: str, vigencia_fin: str) -> str:
    """Un año → ANUAL; un mes → DECLARACION MENSUAL; otro periodo → PERIODICA."""
    dias = (_parsear_fecha_negocio(vigencia_fin) - _parsear_fecha_negocio(vigencia_inicio)).days
    if 330 <= dias <= 370:
        return "ANUAL"
    if 26 <= dias <= 32:
        return "MENSUAL"
    return "PERIODICA"


def seleccionar_tipo_vigencia(page, vigencia_inicio: str, vigencia_fin: str) -> None:
    """Elige "Tipo de Vigencia" según la duración del aviso.

    El campo se ubica por su etiqueta y la opción por palabra clave (ANUAL,
    MENSUAL, PERIODICA) para no depender del id ni del texto exacto. Si no se
    encuentra, se conserva el valor por defecto y se deja aviso en el log.
    """
    tipo = tipo_vigencia_por_fechas(vigencia_inicio, vigencia_fin)
    elegido = page.evaluate(
        """(clave) => {
            const sinTildes = t => (t || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').toUpperCase();
            const label = [...document.querySelectorAll('label')]
                .find(l => sinTildes(l.innerText).includes('TIPO DE VIGENCIA'));
            if (!label) return null;
            let select = label.htmlFor ? document.getElementById(label.htmlFor) : null;
            if (!select) {
                const grupo = label.closest('.form-group, .row, div');
                select = grupo ? grupo.querySelector('select') : null;
            }
            if (!select) return null;
            const opcion = [...select.options].find(o => sinTildes(o.text).includes(clave));
            if (!opcion) return null;
            select.value = opcion.value;
            select.dispatchEvent(new Event('change', { bubbles: true }));
            if (window.jQuery) window.jQuery(select).trigger('change');
            return opcion.text.trim();
        }""",
        tipo,
    )
    if elegido:
        logger.info("Tipo de Vigencia seleccionado: {} ({} - {})", elegido, vigencia_inicio, vigencia_fin)
    else:
        logger.warning(
            "No se pudo seleccionar Tipo de Vigencia '{}' ({} - {}); se conserva el valor por defecto.",
            tipo,
            vigencia_inicio,
            vigencia_fin,
        )


def _parsear_fecha_negocio(fecha: str) -> datetime:
    """Valida y normaliza una fecha de negocio sin alterar su significado.

    Los extractores del proyecto entregan fechas como DD/MM/YYYY. Se tolera
    YYYY-MM-DD únicamente como formato técnico ya normalizado. Cualquier otro
    valor falla antes de interactuar con NetPólizas.
    """
    valor = str(fecha or "").strip()
    if not valor:
        raise ValueError("Fecha vacía")

    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(valor, formato)
        except ValueError:
            continue

    raise ValueError(f"Formato de fecha no soportado: {fecha!r}")


def convertir_fecha_input_date(fecha_ddmmyyyy: str) -> str:
    """Compatibilidad: devuelve YYYY-MM-DD para inputs HTML type=date."""
    return _parsear_fecha_negocio(fecha_ddmmyyyy).strftime("%Y-%m-%d")


def _normalizar_valor_fecha_dom(valor: str) -> str | None:
    valor = str(valor or "").strip()
    if not valor:
        return None

    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(valor, formato).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def asegurar_fechas_poliza(page, pdf_data) -> None:
    """Revisa Vigencia Inicio, Vigencia Fin y Fecha Emisión justo antes de Guardar.

    Al llenar un campo, NetPolizas puede cambiar otro por su cuenta (pasó que
    Vigencia Fin quedó igual a Vigencia Inicio). Si alguno ya no coincide con
    el PDF, se vuelve a escribir; si aun así no queda, no se guarda la póliza.
    """
    campos = (
        ("#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio"),
        ("#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin"),
        ("#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión"),
    )

    def distintos() -> list[tuple[str, str, str, str]]:
        malos = []
        for selector, fecha, nombre in campos:
            if not fecha or page.locator(selector).count() == 0:
                continue
            esperado = _parsear_fecha_negocio(fecha).strftime("%Y-%m-%d")
            actual = page.locator(selector).first.input_value().strip()
            if _normalizar_valor_fecha_dom(actual) != esperado:
                malos.append((selector, fecha, nombre, actual))
        return malos

    for intento in range(2):
        malos = distintos()
        if not malos:
            logger.info("Fechas verificadas antes de Guardar: inicio, fin y emisión coinciden con el PDF.")
            return
        for selector, fecha, nombre, actual in malos:
            logger.warning(f"{nombre} cambió a {actual!r} antes de Guardar; se vuelve a escribir {fecha}.")
            llenar_fecha_netpolizas(page, selector, fecha, nombre)

    malos = distintos()
    if malos:
        detalle = ", ".join(f"{nombre}={actual!r} (debe ser {fecha})" for _, fecha, nombre, actual in malos)
        raise RuntimeError(f"NetPolizas no conserva las fechas de la póliza: {detalle}. No se guardó.")
    logger.info("Fechas verificadas antes de Guardar: inicio, fin y emisión coinciden con el PDF.")


def llenar_fecha_netpolizas(page, selector: str, fecha: str, nombre_campo: str):
    """Escribe fechas de creación en DD/MM/YYYY y verifica el resultado.

    NetPólizas trabaja visualmente las fechas de creación como DD/MM/YYYY.
    Por ello ese es el formato de negocio que siempre intentamos introducir.
    Si el navegador expone un input HTML ``type=date``, su valor DOM necesariamente
    queda en ISO (YYYY-MM-DD); en ese caso se usa la representación técnica
    equivalente sin cambiar la fecha real.

    Si el primer intento no conserva exactamente día/mes/año, se hace un segundo
    llenado automático antes de abortar. Así una máscara/date-picker no obliga al
    usuario a corregir manualmente la póliza.
    """
    objetivo = _parsear_fecha_negocio(fecha)
    objetivo_iso = objetivo.strftime("%Y-%m-%d")
    objetivo_latino = objetivo.strftime("%d/%m/%Y")

    campo = page.locator(selector).first
    if campo.count() == 0:
        raise RuntimeError(f"No se encontró campo {nombre_campo}: {selector}")

    tipo = (campo.get_attribute("type") or "text").strip().lower()

    def _escribir(valor_visible: str) -> None:
        campo.fill("")
        # Los controles normales/date-picker de NetPólizas reciben DD/MM/YYYY.
        # Un input nativo type=date solo admite ISO por especificación HTML.
        valor_dom = objetivo_iso if tipo == "date" else valor_visible
        campo.fill(valor_dom)
        campo.dispatch_event("input")
        campo.dispatch_event("change")
        campo.blur()
        page.wait_for_timeout(250)

    logger.info(
        f"Llenando {nombre_campo}: origen={fecha} | formato negocio={objetivo_latino} | control={tipo}"
    )

    _escribir(objetivo_latino)
    valor_dom = campo.input_value().strip()
    valor_dom_iso = _normalizar_valor_fecha_dom(valor_dom)

    if valor_dom_iso != objetivo_iso:
        logger.warning(
            f"{nombre_campo} no conservó la fecha en el primer intento "
            f"(DOM={valor_dom!r}); reintentando automáticamente en DD/MM/YYYY."
        )
        _escribir(objetivo_latino)
        valor_dom = campo.input_value().strip()
        valor_dom_iso = _normalizar_valor_fecha_dom(valor_dom)

    if valor_dom_iso != objetivo_iso:
        raise RuntimeError(
            f"No fue posible fijar {nombre_campo} correctamente después del reintento automático. "
            f"Esperado={objetivo_latino} | DOM={valor_dom!r} | type={tipo}"
        )

    logger.info(
        f"{nombre_campo} establecida correctamente: {objetivo_latino} "
        f"(DOM={valor_dom})"
    )


def hay_error_visible(page) -> bool:
    selectores_error = [
        ".alert-danger:visible",
        ".alert-warning:visible",
        ".help-block:visible",
        ".text-danger:visible",
        ".error:visible",
    ]

    for selector in selectores_error:
        try:
            loc = page.locator(selector)

            if loc.count() > 0:
                texto = loc.first.inner_text(timeout=1000).strip()

                if texto:
                    return True

        except Exception:
            continue

    return False


def imprimir_mensajes_visibles(page):
    selectores = [
        ".alert:visible",
        ".alert-danger:visible",
        ".alert-warning:visible",
        ".help-block:visible",
        ".text-danger:visible",
        ".error:visible",
    ]

    for selector in selectores:
        try:
            loc = page.locator(selector)

            for i in range(loc.count()):
                texto = loc.nth(i).inner_text(timeout=700).strip()

                if texto:
                    logger.warning(f"Mensaje visible {selector}: {texto}")

        except Exception:
            continue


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

# ---------------------------------------------------------------------------
# MAPFRE
# ---------------------------------------------------------------------------

def _alternativas_compania_mapfre(compania: str) -> list[str]:
    value = normalizar_texto(compania)
    if "eps" in value:
        return ["MAPFRE EPS", "MAPFRE PERU EPS", "MAPFRE"]
    if "vida" in value:
        return ["MAPFRE VIDA", "MAPFRE PERU VIDA", "MAPFRE"]
    return [
        "MAPFRE PERU",
        "MAPFRE PERÚ",
        "MAPFRE PERU COMPAÑIA DE SEGUROS Y REASEGUROS",
        "MAPFRE PERÚ COMPAÑÍA DE SEGUROS Y REASEGUROS",
        "MAPFRE",
    ]


def _alternativas_ramo_mapfre(ramo: str) -> list[str]:
    value = normalizar_texto(ramo)
    if value == normalizar_texto("SCTR"):
        return ["SCTR"]
    if "formacion laboral" in value:
        return ["FORMACION LABORAL", "FORMACIÓN LABORAL"]
    if "salud eps" in value:
        return ["SALUD EPS", "SALUD - EPS", "EPS"]
    if "vida" in value and "ley" in value:
        return ["VIDA - LEY", "VIDA LEY", "VIDA-LEY"]
    return [ramo]


def _alternativas_producto_mapfre(producto: str) -> list[str]:
    value = normalizar_texto(producto)
    if "pens" in value:
        return [
            "PENSION | SCTR - Pensiones",
            "SCTR - Pensiones",
            "Pensiones",
            "PENSION",
        ]
    if value == normalizar_texto("SALUD"):
        return ["SALUD", "SCTR Salud", "SCTR - Salud", "SCTR SALUD"]
    if "plan a" in value:
        return ["PLAN A", "PLAN-A"]
    if "plan individual" in value:
        return ["PLAN INDIVIDUAL", "INDIVIDUAL"]
    return [producto]


def _seleccionar_moneda_poliza(page, moneda: str) -> None:
    moneda_normalizada = normalizar_texto(moneda)
    if moneda_normalizada in {"us$", "usd", "dolares", "dolar"}:
        objetivo = "US$"
    elif moneda_normalizada in {"s/.", "s/", "soles", "sol", "pen"}:
        objetivo = "S/."
    else:
        raise RuntimeError(f"Moneda no reconocida para creación de póliza: {moneda}")
    alternativas = (
        ["US$", "USD", "DOLARES", "DÓLARES", "DOLAR", "DÓLAR"]
        if objetivo == "US$"
        else ["S/.", "S/", "SOLES", "PEN"]
    )

    # El nombre exacto del ID puede variar según la versión de NetPolizas.
    for select_id in ("monedas_id", "moneda_id", "moneda"):
        if page.locator(f"#{select_id}").count() == 0:
            continue
        seleccionar_campo_netpolizas(
            page=page,
            select_id=select_id,
            texto_objetivo=objetivo,
            nombre_campo="Moneda",
            textos_alternativos=alternativas,
        )
        return

    # S/. suele ser el valor por defecto. Solo es un error si se requiere dólar.
    if objetivo == "US$":
        raise RuntimeError(
            "No se encontró el campo Moneda para seleccionar US$. "
            "IDs revisados: monedas_id, moneda_id, moneda."
        )
    logger.info("Campo Moneda no detectado; se conserva S/. por defecto.")


def crear_poliza_mapfre(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf
    compania = getattr(registro, "compania", None) or pdf_data.compania
    ramo = pdf_data.ramo or getattr(registro, "ramo", None)
    producto = pdf_data.producto or getattr(registro, "producto", None)
    moneda = pdf_data.moneda or getattr(registro, "moneda", None)

    logger.info(
        "Creando póliza MAPFRE: "
        f"poliza={poliza_certf} | compania={compania} | ramo={ramo} | "
        f"producto={producto} | moneda={moneda}"
    )

    if not all((poliza_certf, compania, ramo, producto, moneda, pdf_data.vigencia_inicio, pdf_data.vigencia_fin, pdf_data.fecha_emision)):
        logger.warning("Datos incompletos para crear póliza MAPFRE.")
        return False
    if not formulario_crear_poliza_abierto(page):
        return False

    try:
        llenar_input(page, "#poliza_certf", poliza_certf, "Póliza/Certificado")
        seleccionar_campo_netpolizas(
            page, "companias_id", compania, "Compañía",
            _alternativas_compania_mapfre(compania),
        )
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        seleccionar_campo_netpolizas(
            page, "ramos_id", ramo, "Ramo",
            _alternativas_ramo_mapfre(ramo),
        )
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        seleccionar_campo_netpolizas(
            page, "ramos_productos_id", producto, "Producto",
            _alternativas_producto_mapfre(producto),
        )
        _seleccionar_moneda_poliza(page, moneda)

        # Sin liquidación ("PDF de avisos") no hay %: queda el que pone NetPolizas.
        if registro.comision is not None:
            llenar_input(page, "#comision_compania", str(registro.comision), "% Comisión Compañía")
        seleccionar_tipo_vigencia(page, pdf_data.vigencia_inicio, pdf_data.vigencia_fin)
        llenar_fecha_netpolizas(page, "#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio")
        llenar_fecha_netpolizas(page, "#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin")
        llenar_fecha_netpolizas(page, "#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first
        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar para MAPFRE.")
            return False
        guardar.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza MAPFRE guardada correctamente: {poliza_certf}")
        return True
    except Exception as error:
        logger.exception(f"Error creando póliza MAPFRE: {error}")
        imprimir_mensajes_visibles(page)
        return False


def crear_poliza_la_positiva(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    """Crea una póliza La Positiva usando el mapeo ya resuelto desde TXT/PDF.

    No inventa ramo/producto: ambos deben llegar resueltos. La única excepción
    es RESPONSABILIDAD CIVIL, cuya resolución temporal/ambigua ya queda marcada
    por el extractor PDF para que el resultado recomiende revisión.
    """
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf or registro.poliza_certf
    compania = getattr(pdf_data, "compania", None) or getattr(registro, "compania", None) or "LA POSITIVA"
    ramo = getattr(pdf_data, "ramo", None) or getattr(registro, "ramo", None)
    producto = getattr(pdf_data, "producto", None) or getattr(registro, "producto", None)
    moneda = getattr(pdf_data, "moneda", None) or getattr(registro, "moneda", None)

    logger.info(
        "Creando póliza La Positiva: "
        f"poliza={poliza_certf} | compania={compania} | ramo={ramo} | "
        f"producto={producto} | moneda={moneda}"
    )

    if not all((
        poliza_certf,
        compania,
        ramo,
        producto,
        moneda,
        getattr(pdf_data, "vigencia_inicio", None),
        getattr(pdf_data, "vigencia_fin", None),
        getattr(pdf_data, "fecha_emision", None),
    )):
        logger.warning("Datos incompletos para crear póliza La Positiva.")
        return False
    if not formulario_crear_poliza_abierto(page):
        return False

    try:
        llenar_input(page, "#poliza_certf", poliza_certf, "Póliza/Certificado")
        seleccionar_campo_netpolizas(
            page,
            "companias_id",
            compania,
            "Compañía",
            ["LA POSITIVA"],
        )
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        seleccionar_campo_netpolizas(page, "ramos_id", ramo, "Ramo", [ramo])
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        seleccionar_campo_netpolizas(
            page,
            "ramos_productos_id",
            producto,
            "Producto",
            [producto],
        )
        _seleccionar_moneda_poliza(page, moneda)

        # Sin liquidación ("PDF de avisos") no hay %: queda el que pone NetPolizas.
        if registro.comision is not None:
            llenar_input(page, "#comision_compania", str(registro.comision), "% Comisión Compañía")
        llenar_fecha_netpolizas(page, "#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio")
        llenar_fecha_netpolizas(page, "#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin")
        llenar_fecha_netpolizas(page, "#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first
        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar para La Positiva.")
            return False
        guardar.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza La Positiva guardada correctamente: {poliza_certf}")
        return True
    except Exception as error:
        logger.exception(f"Error creando póliza La Positiva: {error}")
        imprimir_mensajes_visibles(page)
        return False
