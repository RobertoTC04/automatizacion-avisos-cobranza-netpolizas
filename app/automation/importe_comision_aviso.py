"""Revisión del "Importe Comisión Compañía" de un aviso de cobranza.

Se usa en Sanitas (SCTR, Potestativo Familiar, Plan Regular) y Protecta SCTR,
también en notas de crédito, cuando la póliza ya existía y se tiene la
liquidación: el aviso toma el % de la póliza y el importe puede no coincidir
con el de la liquidación.

Pasos (desde la lista Primas/Plan de Pagos del aviso):
1. Botón "Editar" de la fila del aviso.
2. Se lee "Importe Comisión Compañía". Si coincide con la liquidación, no se
   toca nada ni se guarda.
3. Si no coincide, se cambia solo ese importe (NetPolizas ajusta el % solo).
   Si al cambiarlo se mueve algún otro dato que no sea de comisión, no se guarda.
4. Botón "Guardar" y se vuelve a abrir el aviso para confirmar el importe.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Callable

from app.automation.crear_poliza import hay_error_visible, imprimir_mensajes_visibles
from app.core.logger import logger


ETIQUETA_IMPORTE = "IMPORTE COMISION COMPANIA"
MARCA_CAMPO = "data-importe-comision"


@dataclass
class RevisionImporte:
    estado: str  # OK | CORREGIDO | REVISAR_A_MANO
    mensaje: str | None = None


def _monto(valor: float) -> str:
    return f"{valor:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def _numero(texto: str | None) -> float | None:
    limpio = (texto or "").strip().replace(",", "")
    try:
        return round(float(limpio), 2)
    except ValueError:
        return None


def _sin_tildes(texto: str) -> str:
    return unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode().upper()


def _abrir_editar(page, aviso: str) -> bool:
    """En la lista Primas/Plan de Pagos, abre "Editar" de la única fila del aviso."""
    page.get_by_role("textbox", name="Buscar").fill(aviso)
    page.keyboard.press("Enter")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(800)

    filas = page.locator("tbody tr").filter(has_text=aviso)
    if filas.count() != 1:
        logger.warning("Aviso {}: se esperaba 1 fila en Primas y hay {}.", aviso, filas.count())
        return False

    editar = filas.first.locator("a, button").filter(has_text=re.compile(r"Editar", re.I))
    if editar.count() != 1:
        logger.warning("Aviso {}: no se encontró un único botón Editar en su fila.", aviso)
        return False

    editar.first.click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1000)
    return "EDITAR PRIMAS" in _sin_tildes(page.locator("body").inner_text())


def _leer_formulario(page) -> dict[str, str] | None:
    """Etiqueta -> valor de cada campo. Marca el campo del importe de la compañía."""
    return page.evaluate(
        """([etiquetaImporte, marca]) => {
            const sinTildes = t => (t || '').normalize('NFD').replace(/[\\u0300-\\u036f]/g, '')
                .replace(/[*\\s]+/g, ' ').trim().toUpperCase();
            const datos = {};
            let marcado = false;
            for (const label of document.querySelectorAll('label')) {
                let campo = label.htmlFor ? document.getElementById(label.htmlFor) : null;
                if (!campo) {
                    const grupo = label.closest('.form-group, .row');
                    campo = grupo ? grupo.querySelector('input, select, textarea') : null;
                }
                if (!campo) continue;
                const nombre = sinTildes(label.innerText);
                datos[nombre] = campo.value;
                if (nombre === etiquetaImporte) {
                    campo.setAttribute(marca, '1');
                    marcado = true;
                }
            }
            return marcado ? datos : null;
        }""",
        [ETIQUETA_IMPORTE, MARCA_CAMPO],
    )


def revisar_importe_comision_aviso(
    page,
    aviso: str,
    importe_liquidacion: float,
    abrir_lista_primas: Callable[[], bool],
) -> RevisionImporte:
    """abrir_lista_primas: busca el aviso y deja abierta su lista Primas/Plan de Pagos.

    En una devolución NetPolizas guarda el importe en negativo: se compara sin
    el signo y, al corregir, se conserva el negativo.
    """
    correcto = round(abs(float(importe_liquidacion)), 2)
    a_mano = RevisionImporte(
        "REVISAR_A_MANO",
        f"No se pudo revisar el importe de comisión del aviso {aviso} "
        f"(liquidación {_monto(correcto)}). Revísalo manualmente.",
    )

    if not abrir_lista_primas() or not _abrir_editar(page, aviso):
        return a_mano

    datos = _leer_formulario(page)
    con_signo = _numero(datos.get(ETIQUETA_IMPORTE)) if datos else None
    if con_signo is None:
        logger.warning("Aviso {}: no se encontró el campo Importe Comisión Compañía.", aviso)
        return a_mano
    negativo = con_signo < 0
    actual = abs(con_signo)

    if actual == correcto:
        logger.info("Aviso {}: importe de comisión correcto ({}).", aviso, actual)
        return RevisionImporte("OK")

    no_coincide = RevisionImporte(
        "REVISAR_A_MANO",
        f"Importe de comisión del aviso ({_monto(actual)}) no coincide con la "
        f"liquidación ({_monto(correcto)}). Corrígelo manualmente.",
    )

    logger.info("Aviso {}: importe de comisión {} -> {}.", aviso, actual, correcto)
    campo = page.locator(f"[{MARCA_CAMPO}='1']").first
    campo.fill(f"{-correcto if negativo else correcto:.2f}")
    campo.press("Tab")
    page.wait_for_timeout(800)

    # Solo pueden moverse los datos de comisión (el % se ajusta solo).
    despues = _leer_formulario(page) or {}
    movidos = [
        nombre for nombre, valor in datos.items()
        if "COMISION" not in nombre and despues.get(nombre) != valor
    ]
    if movidos:
        logger.warning("Aviso {}: al cambiar el importe se movieron {}; no se guarda.", aviso, movidos)
        return no_coincide

    guardar = page.get_by_role("button", name="Guardar")
    if guardar.count() == 0:
        logger.warning("Aviso {}: no se encontró el botón Guardar.", aviso)
        return no_coincide
    guardar.first.click()
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(2000)

    if hay_error_visible(page):
        logger.warning("Aviso {}: NetPolizas mostró un error al guardar el importe.", aviso)
        imprimir_mensajes_visibles(page)
        return no_coincide

    # Confirmar volviendo a abrir el aviso.
    if not abrir_lista_primas() or not _abrir_editar(page, aviso):
        return no_coincide
    guardado = _numero((_leer_formulario(page) or {}).get(ETIQUETA_IMPORTE))
    if guardado is None or abs(guardado) != correcto:
        logger.warning("Aviso {}: el importe guardado es {} y debía ser {}.", aviso, guardado, correcto)
        return no_coincide

    logger.success("Aviso {}: importe de comisión corregido de {} a {}.", aviso, actual, correcto)
    return RevisionImporte(
        "CORREGIDO",
        f"Importe de comisión corregido de {_monto(actual)} a {_monto(correcto)}. Verifícalo en el aviso.",
    )


def revisar_importe_si_corresponde(workflow, page, registro, pdf_data) -> str | None:
    """Sanitas (SCTR, Potestativo, Plan Regular) y Protecta SCTR, también en
    notas de crédito. Devuelve la nota para la tarjeta.

    No se revisa si el flujo lo tiene apagado o si no hay importe de la
    liquidación (entrada "PDF de avisos").
    """
    from app.core.credit_note import aviso_netpolizas_nota_credito

    importe = getattr(registro, "monto_comision", None)
    if not getattr(workflow, "revisa_importe_comision", False) or not importe:
        return None

    aviso = aviso_netpolizas_nota_credito(registro)
    try:
        revision = revisar_importe_comision_aviso(
            page,
            aviso,
            importe,
            lambda: workflow._buscar_aviso(page, aviso, pdf_data),
        )
    except Exception as error:
        logger.exception("Aviso {}: error revisando el importe de comisión: {}", aviso, error)
        return (
            f"No se pudo revisar el importe de comisión del aviso {aviso} "
            f"(liquidación {_monto(round(abs(float(importe)), 2))}). Revísalo manualmente."
        )
    return revision.mensaje
