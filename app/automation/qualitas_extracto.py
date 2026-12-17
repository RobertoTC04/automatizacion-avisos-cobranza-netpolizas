"""Quálitas: registrar el vehículo de la póliza en Extracto (Materia Asegurada).

Después de registrar el aviso y subir sus PDFs (aviso y póliza):
1. Pólizas -> Aviso de Cobranza -> fila de la póliza -> botón "Extracto".
2. Si la placa ya figura en la tabla de Materia Asegurada, no se hace nada
   (no se registran dos placas iguales).
3. Si no figura: "Añadir" -> "Información del Vehículo" -> se escribe la placa y
   NetPolizas autocompleta los datos.
4. De Placa a Color todo debe quedar lleno (Placa, Clase, Uso, Motor, Serie,
   Marca, Modelo, Año, Color). Lo que NetPolizas no llenó se completa con la
   póliza (Serie = Chasis). El resto de campos no importa.
5. Guardar. Si algún campo obligatorio no se pudo llenar, NO se guarda: se avisa
   para completarlo a mano.

Los campos se ubican por el texto de su etiqueta en pantalla.
"""

import unicodedata

from app.automation.crear_poliza import seleccionar_campo_netpolizas
from app.automation.menu import POLIZAS_URL
from app.core.logger import logger


CAMPOS_OBLIGATORIOS = ("Placa", "Clase", "Uso", "Motor", "Serie", "Marca", "Modelo", "Año", "Color")


def _normalizar(texto) -> str:
    texto = unicodedata.normalize("NFD", str(texto or "").upper())
    return " ".join("".join(c for c in texto if unicodedata.category(c) != "Mn").split())


def _marcar_campo(page, etiqueta: str) -> str | None:
    """Marca el input/select de la etiqueta visible y devuelve su selector."""
    marca = f"auto-{_normalizar(etiqueta).replace(' ', '-').lower()}"
    encontrado = page.evaluate(
        """([etiqueta, marca]) => {
            const norm = t => (t || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '')
                .replace('*', '').trim().toUpperCase();
            const buscada = norm(etiqueta);
            for (const label of document.querySelectorAll('label')) {
                if (norm(label.textContent) !== buscada || !label.offsetParent) continue;
                let control = label.htmlFor ? document.getElementById(label.htmlFor) : null;
                if (!control) {
                    const grupo = label.closest('.form-group, .row, tr, div');
                    control = grupo && grupo.querySelector('input:not([type=hidden]), select, textarea');
                }
                if (control) { control.setAttribute('data-auto-campo', marca); return true; }
            }
            return false;
        }""",
        [etiqueta, marca],
    )
    return f'[data-auto-campo="{marca}"]' if encontrado else None


def _valor_campo(page, selector: str) -> str:
    """Texto del campo; un select en "** Selecciona..." cuenta como vacío."""
    valor = page.evaluate(
        """(sel) => {
            const el = document.querySelector(sel);
            if (!el) return '';
            if (el.tagName === 'SELECT') {
                const op = el.options[el.selectedIndex];
                return op && op.value ? op.text.trim() : '';
            }
            return (el.value || '').trim();
        }""",
        selector,
    )
    return "" if "SELECCIONA" in _normalizar(valor) else valor


def _es_select(page, selector: str) -> bool:
    return bool(page.evaluate("(sel) => document.querySelector(sel)?.tagName === 'SELECT'", selector))


def _completar_campo(page, etiqueta: str, valor: str | None) -> bool:
    """Llena el campo solo si está vacío. Devuelve True si al final quedó lleno."""
    selector = _marcar_campo(page, etiqueta)
    if not selector:
        logger.warning("Extracto: no se encontró el campo {}.", etiqueta)
        return False
    if _valor_campo(page, selector):
        return True
    if not valor:
        return False

    try:
        if _es_select(page, selector):
            select_id = page.evaluate("(sel) => document.querySelector(sel).id", selector)
            if not select_id:
                return False
            seleccionar_campo_netpolizas(page=page, select_id=select_id, texto_objetivo=valor, nombre_campo=etiqueta)
        else:
            page.locator(selector).first.fill(str(valor))
        page.wait_for_timeout(400)
    except Exception as error:
        logger.warning("Extracto: no se pudo llenar {} con {}: {}", etiqueta, valor, error)
    return bool(_valor_campo(page, selector))


def abrir_extracto(page, aviso: str, poliza: str) -> bool:
    """Pólizas -> Aviso de Cobranza -> botón Extracto de la fila de la póliza."""
    page.goto(POLIZAS_URL)
    page.wait_for_load_state("networkidle")
    page.get_by_role("link", name="Aviso de Cobranza").click()
    page.locator("#aviso_cob").fill(aviso)
    page.locator("#search2").locator('input[type="submit"][value="Buscar"]').click()
    page.wait_for_load_state("networkidle")

    filas = page.locator("tr").filter(has=page.locator("a").filter(has_text="Extracto"))
    for indice in range(filas.count()):
        fila = filas.nth(indice)
        if poliza in fila.inner_text():
            fila.locator("a").filter(has_text="Extracto").first.click()
            page.wait_for_load_state("networkidle")
            return True
    logger.warning("Extracto: no se encontró la fila de la póliza {} (aviso {}).", poliza, aviso)
    return False


def registrar_vehiculo_extracto(page, aviso: str, vehiculo) -> tuple[bool, str]:
    """Registra la placa de la póliza en Extracto si todavía no está.

    Devuelve (ok, mensaje). Nunca lanza error: si algo falla, se informa.
    """
    placa = getattr(vehiculo, "placa", None)
    poliza = getattr(vehiculo, "poliza_certf", None)
    if not placa or not poliza:
        return False, "No se leyó la placa de la póliza: registra el vehículo a mano en Extracto."

    try:
        if not abrir_extracto(page, aviso, poliza):
            return False, f"No se pudo abrir Extracto de la póliza {poliza}: registra la placa {placa} a mano."

        tabla = " ".join(page.locator("table tbody").all_inner_texts())
        if _normalizar(placa) in _normalizar(tabla):
            logger.info("Extracto {}: la placa {} ya está registrada.", poliza, placa)
            return True, f"Placa {placa} ya estaba en Extracto."

        page.get_by_role("link", name="Añadir").first.click()
        page.wait_for_load_state("networkidle")
        page.get_by_text("Información del Vehículo", exact=False).first.click()
        page.wait_for_timeout(600)

        selector_placa = _marcar_campo(page, "Placa")
        if not selector_placa:
            return False, f"No apareció el campo Placa en Extracto: registra la placa {placa} a mano."
        campo_placa = page.locator(selector_placa).first
        campo_placa.fill(placa)
        campo_placa.press("Tab")  # NetPolizas autocompleta al salir del campo.
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2500)

        datos_poliza = {
            "Placa": placa,
            "Uso": getattr(vehiculo, "uso", None),
            "Motor": getattr(vehiculo, "motor", None),
            "Serie": getattr(vehiculo, "serie", None),
            "Marca": getattr(vehiculo, "marca", None),
            "Modelo": getattr(vehiculo, "modelo", None),
            "Año": getattr(vehiculo, "anio", None),
            "Color": getattr(vehiculo, "color", None),
            "Clase": None,  # La póliza no la trae; solo sirve si NetPolizas la llenó.
        }
        faltan = [
            etiqueta for etiqueta in CAMPOS_OBLIGATORIOS
            if not _completar_campo(page, etiqueta, datos_poliza.get(etiqueta))
        ]
        if faltan:
            logger.warning("Extracto {}: faltan {}; no se guarda.", poliza, ", ".join(faltan))
            return False, (
                f"Extracto de la póliza {poliza}: placa {placa} sin guardar porque faltan "
                f"{', '.join(faltan)}. Complétalo a mano."
            )

        page.get_by_role("button", name="Guardar", exact=True).click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(1500)
        logger.success("Extracto {}: placa {} registrada.", poliza, placa)
        return True, f"Placa {placa} registrada en Extracto."

    except Exception as error:
        logger.warning("Extracto {}: error registrando la placa {}: {}", poliza, placa, error)
        return False, f"No se pudo registrar la placa {placa} en Extracto ({error}). Hazlo a mano."
