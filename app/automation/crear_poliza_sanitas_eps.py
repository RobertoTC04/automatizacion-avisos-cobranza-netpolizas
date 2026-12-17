"""Creación de pólizas Sanitas de planes EPS en NetPolizas.

- Potestativo Familiar: ramo EPS, producto EPS.
- Plan Regular: ramo SALUD, producto PLAN REGULAR.

La creación de SCTR Salud (crear_poliza_sanitas_sctr_salud) no se modifica;
aquí solo se reutilizan las acciones comunes del formulario.
"""

from app.automation.crear_poliza import (
    COMPANIA_SANITAS,
    _seleccionar_moneda_poliza,
    asegurar_fechas_poliza,
    formulario_crear_poliza_abierto,
    hay_error_visible,
    imprimir_mensajes_visibles,
    llenar_fecha_netpolizas,
    llenar_input,
    seleccionar_campo_netpolizas,
    seleccionar_tipo_vigencia,
)
from app.core.logger import logger


def crear_poliza_sanitas_eps(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    """
    Crea una póliza Sanitas Potestativo Familiar / Plan Regular desde el
    formulario Añadir Póliza.

    Precondición:
        La página ya debe estar en el formulario de Añadir Póliza del cliente.

    Retorna:
        True  -> póliza guardada sin errores visibles.
        False -> no se pudo guardar.
    """
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf
    ramo = pdf_data.ramo or registro.ramo
    producto = pdf_data.producto or registro.producto
    moneda_pdf = getattr(pdf_data, "moneda", None)
    moneda = moneda_pdf or "S/."

    logger.info(
        f"Creando póliza Sanitas {pdf_data.concepto or ''}: {poliza_certf} | "
        f"ramo={ramo} | producto={producto} | moneda={moneda}"
    )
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
            texto_objetivo=ramo,
            nombre_campo="Ramo",
        )

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_productos_id",
            texto_objetivo=producto,
            nombre_campo="Producto",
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

        logger.info("Campos de creación de póliza Sanitas EPS llenados correctamente.")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first

        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar.")
            return False

        guardar.click()

        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            logger.warning("NetPolizas mostró error después de guardar la póliza Sanitas EPS.")
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza Sanitas EPS guardada correctamente: {poliza_certf}")
        return True

    except Exception as error:
        logger.exception(f"Error creando póliza Sanitas EPS: {error}")
        imprimir_mensajes_visibles(page)
        return False
