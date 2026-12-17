"""NetPolizas: pólizas Protecta Vida Ley Trabajadores.

- crear_poliza_protecta_vida_ley: crea la póliza (ramo VIDA - LEY, producto
  EMPLEADOS / OBREROS) con el % de la liquidación y las fechas del PDF.
- crear_poliza_protecta_ramo: el mismo formulario con otro ramo/producto (SOAT).
- revisar_comision_poliza: si la póliza ya existe, compara su "% Comisión
  Compañía" con el de la liquidación y, si no coincide, lo corrige.
  Se hace antes de subir la Trama, porque el aviso toma el % de la póliza.

Por seguridad, al corregir solo se cambia el %: si al editar NetPolizas
mueve cualquier otro campo, no se guarda y se pide revisarlo a mano.
"""

from dataclasses import dataclass
from urllib.parse import urljoin

from app.automation.clientes import abrir_polizas_del_cliente, buscar_cliente
from app.automation.crear_poliza import (
    COMPANIA_PROTECTA,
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
from app.automation.polizas_cliente import buscar_poliza_cliente
from app.core.logger import logger
from app.models.protecta_vida_ley import PRODUCTO_PROTECTA_VIDA_LEY, RAMO_PROTECTA_VIDA_LEY


def crear_poliza_protecta_vida_ley(page, registro, pdf_data, poliza_certf_override: str | None = None) -> bool:
    """Crea la póliza desde el formulario Añadir Póliza (ya abierto)."""
    return crear_poliza_protecta_ramo(
        page,
        registro,
        pdf_data,
        ramo=RAMO_PROTECTA_VIDA_LEY,
        producto=PRODUCTO_PROTECTA_VIDA_LEY,
        ramos_alternativos=["VIDA - LEY", "VIDA LEY", "VIDA-LEY"],
        productos_alternativos=["EMPLEADOS / OBREROS", "EMPLEADOS/OBREROS", "EMPLEADOS - OBREROS"],
        nombre="Vida Ley",
        poliza_certf_override=poliza_certf_override,
    )


def crear_poliza_protecta_ramo(
    page,
    registro,
    pdf_data,
    *,
    ramo: str,
    producto: str,
    ramos_alternativos: list[str] | None = None,
    productos_alternativos: list[str] | None = None,
    nombre: str,
    poliza_certf_override: str | None = None,
) -> bool:
    """Crea una póliza Protecta (Vida Ley, SOAT) con el % de la liquidación y las fechas del PDF."""
    poliza_certf = poliza_certf_override or pdf_data.poliza_certf
    moneda = getattr(pdf_data, "moneda", None) or "S/."
    logger.info(
        f"Creando póliza Protecta {nombre}: {poliza_certf} | ramo={ramo} | "
        f"producto={producto} | % {registro.comision}"
    )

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
            texto_objetivo=ramo,
            nombre_campo="Ramo",
            textos_alternativos=ramos_alternativos,
        )
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)

        seleccionar_campo_netpolizas(
            page=page,
            select_id="ramos_productos_id",
            texto_objetivo=producto,
            nombre_campo="Producto",
            textos_alternativos=productos_alternativos,
        )
        _seleccionar_moneda_poliza(page, moneda)

        llenar_input(page, "#comision_compania", str(registro.comision), "% Comisión Compañía")

        seleccionar_tipo_vigencia(page, pdf_data.vigencia_inicio, pdf_data.vigencia_fin)
        llenar_fecha_netpolizas(page, "#vigencia_inicio", pdf_data.vigencia_inicio, "Vigencia Inicio")
        llenar_fecha_netpolizas(page, "#vigencia_fin", pdf_data.vigencia_fin, "Vigencia Fin")
        llenar_fecha_netpolizas(page, "#fecha_emision", pdf_data.fecha_emision, "Fecha Emisión")
        logger.info(f"Campos de creación de póliza {nombre} llenados correctamente.")

        asegurar_fechas_poliza(page, pdf_data)
        guardar = page.locator('input[type="submit"][value="Guardar"]').first
        if guardar.count() == 0:
            logger.warning("No se encontró el botón Guardar.")
            return False

        guardar.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(3000)

        if hay_error_visible(page):
            logger.warning(f"NetPolizas mostró error después de guardar la póliza {nombre}.")
            imprimir_mensajes_visibles(page)
            return False

        logger.success(f"Póliza {nombre} guardada correctamente: {poliza_certf}")
        return True

    except Exception as error:
        logger.exception(f"Error creando póliza Protecta {nombre}: {error}")
        imprimir_mensajes_visibles(page)
        return False


# ---------------------------------------------------------------------------
# Revisión del % de comisión de una póliza existente
# ---------------------------------------------------------------------------

@dataclass
class RevisionComision:
    estado: str  # NO_EXISTE | COINCIDE | CORREGIDO | REVISAR_A_MANO
    mensaje: str = ""


def _numero(valor) -> float | None:
    try:
        return float(str(valor).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def _fmt(valor: float) -> str:
    return f"{valor:g}"


def _filas_poliza(page, poliza: str) -> list:
    filas = []
    visibles = page.locator("table tbody tr:visible")
    for i in range(visibles.count()):
        fila = visibles.nth(i)
        try:
            celdas = [c.strip() for c in fila.locator("td").all_inner_texts()]
        except Exception:
            continue
        if poliza in celdas or any(c.split() and c.split()[0] == poliza for c in celdas):
            filas.append(fila)
    return filas


def _url_editar(page, fila) -> str | None:
    """Enlace "Editar" de la fila de la póliza (por href, título o ícono)."""
    enlaces = fila.locator("a")
    candidatos = []
    for i in range(enlaces.count()):
        enlace = enlaces.nth(i)
        try:
            href = enlace.get_attribute("href") or ""
            titulo = " ".join(
                filter(None, [enlace.get_attribute("title"), enlace.inner_text(timeout=500)])
            ).lower()
            iconos = (enlace.inner_html(timeout=500) or "").lower()
        except Exception:
            continue
        candidatos.append(href)
        if not href or href.startswith("#") or "javascript" in href.lower():
            continue
        if (
            "edit" in href.lower()
            or "editar" in titulo
            or "fa-pencil" in iconos
            or "fa-edit" in iconos
            or "glyphicon-pencil" in iconos
        ):
            return urljoin(page.url, href)
    logger.warning("No se encontró enlace Editar en la fila de la póliza. Enlaces: {}", candidatos)
    return None


def _valores_formulario(page) -> dict[str, str]:
    """Valores de todos los campos del formulario que contiene el % de comisión."""
    return page.evaluate(
        """() => {
            const campo = document.querySelector('#comision_compania');
            const form = campo ? campo.closest('form') : null;
            const valores = {};
            if (!form) return valores;
            form.querySelectorAll('input, select, textarea').forEach((el, i) => {
                const tipo = (el.type || '').toLowerCase();
                if (['submit', 'button', 'hidden', 'file'].includes(tipo)) return;
                const clave = el.id || el.name || ('campo_' + i);
                valores[clave] = (tipo === 'checkbox' || tipo === 'radio') ? String(el.checked) : String(el.value);
            });
            return valores;
        }"""
    )


def revisar_comision_poliza(page, ruc: str, poliza: str, porcentaje: float) -> RevisionComision:
    """Compara el % de la póliza con el de la liquidación y lo corrige si hace falta."""
    a_mano = "revisa el % de comisión de la póliza a mano"

    if not ruc:
        return RevisionComision("REVISAR_A_MANO", f"Sin RUC para buscar la póliza {poliza}; {a_mano}.")
    if not buscar_cliente(page, ruc):
        # El cliente se vuelve a revisar en el flujo normal (aviso "Cliente no existe").
        return RevisionComision("NO_EXISTE", "Cliente no encontrado.")
    if not abrir_polizas_del_cliente(page, ruc):
        return RevisionComision("REVISAR_A_MANO", f"No se pudo abrir las pólizas del cliente; {a_mano}.")
    if not buscar_poliza_cliente(page, poliza):
        return RevisionComision("NO_EXISTE", "La póliza no existe; se creará con el % de la liquidación.")

    filas = _filas_poliza(page, poliza)
    if len(filas) != 1:
        return RevisionComision(
            "REVISAR_A_MANO",
            f"Hay {len(filas)} filas para la póliza {poliza}; {a_mano}.",
        )

    url_editar = _url_editar(page, filas[0])
    if not url_editar:
        return RevisionComision("REVISAR_A_MANO", f"No se encontró Editar en la póliza {poliza}; {a_mano}.")

    page.goto(url_editar, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)

    campo = page.locator("#comision_compania").first
    if campo.count() == 0:
        return RevisionComision("REVISAR_A_MANO", f"No aparece el % de comisión al editar la póliza; {a_mano}.")

    actual_texto = campo.input_value()
    actual = _numero(actual_texto)
    if actual is not None and abs(actual - porcentaje) < 0.005:
        logger.success(f"Póliza {poliza}: % de comisión correcto ({actual_texto}).")
        return RevisionComision("COINCIDE")

    antes = _valores_formulario(page)
    campo.fill(_fmt(porcentaje))
    page.wait_for_timeout(500)
    despues = _valores_formulario(page)

    movidos = [
        clave
        for clave in set(antes) | set(despues)
        if clave != "comision_compania" and antes.get(clave) != despues.get(clave)
    ]
    if movidos:
        logger.warning("Póliza {}: al cambiar el % NetPolizas movió otros campos {}; no se guarda.", poliza, movidos)
        return RevisionComision(
            "REVISAR_A_MANO",
            f"Póliza {poliza}: tiene {actual_texto} % y la liquidación {_fmt(porcentaje)} %; "
            f"no se pudo corregir sin mover otros datos, {a_mano}.",
        )

    guardar = page.locator('input[type="submit"][value="Guardar"], button[type="submit"]:has-text("Guardar")').first
    if guardar.count() == 0:
        return RevisionComision("REVISAR_A_MANO", f"No se encontró Guardar al editar la póliza {poliza}; {a_mano}.")

    guardar.click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2500)
    if hay_error_visible(page):
        imprimir_mensajes_visibles(page)
        return RevisionComision("REVISAR_A_MANO", f"NetPolizas mostró un error al guardar la póliza {poliza}; {a_mano}.")

    # Comprobación: volver a abrir la edición y leer el % guardado.
    page.goto(url_editar, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1000)
    guardado = _numero(page.locator("#comision_compania").first.input_value())
    if guardado is None or abs(guardado - porcentaje) >= 0.005:
        return RevisionComision(
            "REVISAR_A_MANO",
            f"Póliza {poliza}: se intentó corregir el % pero no quedó guardado; {a_mano}.",
        )

    mensaje = f"% de comisión de la póliza {poliza} corregido de {actual_texto} a {_fmt(porcentaje)}."
    logger.success(mensaje)
    return RevisionComision("CORREGIDO", mensaje)
