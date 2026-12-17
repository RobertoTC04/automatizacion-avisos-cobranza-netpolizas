"""NetPolizas: crear una póliza Quálitas desde el formulario Añadir Póliza.

Compañía (QUÁLITAS COMPAÑÍA DE SEGUROS S.A.) y ramo (VEHICULOS / AUTOMOVILES |
VEHICULAR) son siempre los mismos. El producto cambia mucho, así que lo elige
el usuario en la pantalla: con el formulario abierto se leen los productos que
ofrece NetPolizas para ese ramo y se pausa para que elija (se sugiere el del
tipo de seguro de la boleta, ej. AMPLIA -> AMPLIA TODO RIESGO).
Solo pasa cuando hay que crear la póliza; si ya existe, no se pregunta nada.

El % sale de la liquidación (sin liquidación no se escribe); vigencia, emisión
y moneda, de la boleta.
"""

import unicodedata

from app.automation.crear_poliza import (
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
from app.application.confirmaciones import hay_pantalla, solicitar_confirmacion
from app.core.logger import logger
from app.models.qualitas import COMPANIA_QUALITAS, RAMO_QUALITAS


def _normalizar(texto: str | None) -> str:
    texto = unicodedata.normalize("NFD", str(texto or "").upper())
    return " ".join("".join(c for c in texto if unicodedata.category(c) != "Mn").split())


def _productos_disponibles(page) -> list[str]:
    """Productos que NetPolizas ofrece para el ramo elegido (sin la opción vacía)."""
    for _ in range(10):
        opciones = page.evaluate(
            """() => [...document.querySelectorAll('#ramos_productos_id option')]
                .filter(o => o.value && o.value.trim() !== '')
                .map(o => o.text.trim())
                .filter(Boolean)"""
        )
        if opciones:
            return list(dict.fromkeys(opciones))
        page.wait_for_timeout(500)
    return []


def elegir_producto_qualitas(page, registro, pdf_data, poliza_certf: str) -> str | None:
    """Pausa para que el usuario elija el producto de la póliza nueva.

    Devuelve el producto elegido, o None si no hubo respuesta (no se crea la póliza).
    Si la ejecución no viene de la pantalla, se usa el sugerido por la boleta.
    """
    opciones = _productos_disponibles(page)
    sugerido_boleta = getattr(pdf_data, "producto", None)
    sugerido = next(
        (opcion for opcion in opciones if _normalizar(opcion) == _normalizar(sugerido_boleta)),
        None,
    )
    tipo_seguro = getattr(pdf_data, "tipo_seguro", None)
    mensajes = []
    if tipo_seguro:
        mensajes.append(f"La boleta dice TIPO SEGURO: {tipo_seguro}.")
    if getattr(pdf_data, "descripcion", None):
        mensajes.append(f"Vehículo: {pdf_data.descripcion}.")
    if not opciones:
        mensajes.append("No se pudo leer la lista de productos de NetPolizas; escribe el producto tal cual figura.")

    respuesta = solicitar_confirmacion({
        "tipo": "producto_qualitas",
        "titulo": f"Quálitas: elige el producto de la póliza nueva {poliza_certf}",
        "descripcion": (
            "Esta póliza no existe en NetPolizas y se va a crear. Compañía y ramo son "
            "siempre los mismos; el producto lo eliges tú."
        ),
        "mensajes": mensajes,
        "opciones_compania": [COMPANIA_QUALITAS],
        "opciones_producto": opciones or ([sugerido_boleta] if sugerido_boleta else []),
        "items": [{
            "aviso": registro.aviso_limpio,
            "poliza": poliza_certf,
            "cliente": getattr(pdf_data, "cliente", None) or registro.cliente,
            "compania": COMPANIA_QUALITAS,
            "compania_origen": "Siempre la misma",
            "ramo": RAMO_QUALITAS,
            "producto": sugerido,
            "producto_en_pdf": bool(sugerido),
        }],
    })

    if respuesta is None:
        # Sin pantalla (ejecución por script): se usa el de la boleta.
        if hay_pantalla():
            logger.warning("Quálitas {}: no se eligió el producto; la póliza no se crea.", poliza_certf)
            return None
        return sugerido or sugerido_boleta

    elegido = ((respuesta.get("items") or {}).get(registro.aviso_limpio) or {}).get("producto")
    if not elegido:
        logger.warning("Quálitas {}: respuesta sin producto; la póliza no se crea.", poliza_certf)
        return None
    logger.info("Quálitas {}: producto elegido por el usuario: {}", poliza_certf, elegido)
    return elegido


def crear_poliza_qualitas(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf
    logger.info(
        f"Creando póliza Quálitas: {poliza_certf} | ramo={RAMO_QUALITAS} | % {registro.comision}"
    )
    if not formulario_crear_poliza_abierto(page):
        logger.warning("No estamos en el formulario de creación de póliza.")
        return False

    try:
        llenar_input(page, "#poliza_certf", poliza_certf, "Póliza/Certificado")
        seleccionar_campo_netpolizas(
            page=page,
            select_id="companias_id",
            texto_objetivo=COMPANIA_QUALITAS,
            nombre_campo="Compañía",
            textos_alternativos=["QUALITAS COMPAÑIA DE SEGUROS", "QUÁLITAS", "QUALITAS"],
        )
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1000)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_id",
            texto_objetivo=RAMO_QUALITAS,
            nombre_campo="Ramo",
            textos_alternativos=["VEHICULOS / AUTOMOVILES", "VEHICULAR"],
        )
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        producto = elegir_producto_qualitas(page, registro, pdf_data, poliza_certf)
        if not producto:
            return False

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_productos_id",
            texto_objetivo=producto,
            nombre_campo="Producto",
        )
        _seleccionar_moneda_poliza(page, getattr(pdf_data, "moneda", None) or "US$")

        # Sin liquidación ("PDF de avisos") no hay %: queda el que pone NetPolizas.
        if registro.comision is not None:
            llenar_input(page, "#comision_compania", str(registro.comision), "% Comisión Compañía")

        seleccionar_tipo_vigencia(page, pdf_data.vigencia_inicio, pdf_data.vigencia_fin)
        llenar_fecha_netpolizas(page, "#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio")
        llenar_fecha_netpolizas(page, "#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin")
        llenar_fecha_netpolizas(page, "#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión")
        logger.info("Campos de creación de póliza Quálitas llenados correctamente.")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first
        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar.")
            return False

        guardar.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            logger.warning("NetPolizas mostró error después de guardar la póliza Quálitas.")
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza Quálitas guardada correctamente: {poliza_certf}")
        return True

    except Exception as error:
        logger.exception(f"Error creando póliza Quálitas: {error}")
        imprimir_mensajes_visibles(page)
        return False
