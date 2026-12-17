"""Comisiones → Factura Comisiones en NetPolizas (solo lectura).

Sirve para saber a qué compañía pertenece una liquidación cuando el PDF no lo
deja claro: se busca la factura PENDIENTE (fila coloreada) cuyo importe es el
total de la liquidación antes de IGV, se abre su formulario y se lee el campo
Compañía. Nunca se presiona Guardar ni Eliminar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urljoin

from app.core.logger import logger


@dataclass
class FacturaComision:
    factura: str
    fecha_emision: str
    compania_listado: str
    moneda: str
    importe: float | None
    estado: str
    coloreada: bool
    editar_url: str | None
    liquidacion_url: str | None

    @property
    def pendiente(self) -> bool:
        return "PENDIENTE" in self.estado.upper()


def _numero(texto: str) -> float | None:
    limpio = re.sub(r"[^\d.,-]", "", texto or "").replace(",", "")
    try:
        return round(float(limpio), 2)
    except ValueError:
        return None


def _es_coloreada(color_css: str) -> bool:
    """Las facturas pendientes salen con fondo rosado en el listado."""
    numeros = [int(n) for n in re.findall(r"\d+", color_css or "")[:3]]
    if len(numeros) < 3:
        return False
    r, g, b = numeros
    return r > 200 and r - g >= 12 and r - b >= 8


def _ir_al_listado(page) -> None:
    link = page.locator("a").filter(has_text=re.compile(r"Factura[s]?\s+(de\s+)?Comisiones", re.I)).first
    if link.count() == 0:
        raise RuntimeError("No se encontró el menú Comisiones → Factura Comisiones en NetPolizas.")
    href = link.get_attribute("href")
    if href and not href.startswith("#") and not href.lower().startswith("javascript"):
        page.goto(urljoin(page.url, href), wait_until="domcontentloaded", timeout=60000)
    else:
        page.locator("a").filter(has_text=re.compile(r"^\s*Comisiones\s*$", re.I)).first.click()
        link.click()
    page.wait_for_load_state("networkidle")
    page.locator("table tbody tr").first.wait_for(state="attached", timeout=20000)


def _buscar(page, texto: str) -> None:
    for selector in (
        'input[name="q"]:visible',
        'input[type="search"]:visible',
        'input[placeholder*="Buscar"]:visible',
    ):
        buscador = page.locator(selector)
        if buscador.count() > 0:
            buscador.first.fill(texto)
            buscador.first.press("Enter")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(800)
            return
    logger.warning("No se encontró el buscador de Facturas de Comisiones; se revisa la primera página.")


def _leer_filas(page) -> list[FacturaComision]:
    datos = page.evaluate(
        """() => {
            const encabezados = [...document.querySelectorAll('table thead th')]
                .map(th => th.innerText.replace(/\\s+/g, ' ').trim().toLowerCase());
            return [...document.querySelectorAll('table tbody tr')]
                .filter(tr => tr.offsetParent !== null)
                .map(tr => {
                    const celdas = [...tr.querySelectorAll('td')]
                        .map(td => td.innerText.replace(/\\s+/g, ' ').trim());
                    const enlace = texto => {
                        const a = [...tr.querySelectorAll('a')]
                            .find(a => a.innerText.toLowerCase().includes(texto));
                        return a ? a.href : null;
                    };
                    const fondoFila = getComputedStyle(tr).backgroundColor;
                    const td = tr.querySelector('td');
                    const fondoCelda = td ? getComputedStyle(td).backgroundColor : '';
                    return {
                        celdas, encabezados,
                        fondo: fondoFila && fondoFila !== 'rgba(0, 0, 0, 0)' ? fondoFila : fondoCelda,
                        editar: enlace('editar'),
                        liquidacion: enlace('liquidaci'),
                    };
                });
        }"""
    )
    filas: list[FacturaComision] = []
    for fila in datos:
        celdas, encabezados = fila["celdas"], fila["encabezados"]
        if len(celdas) < 4:
            continue
        col = {
            (encabezados[i] if i < len(encabezados) and encabezados[i] else f"col{i}"): valor
            for i, valor in enumerate(celdas)
        }
        filas.append(
            FacturaComision(
                factura=col.get("factura", celdas[0]),
                fecha_emision=col.get("fec emision", ""),
                compania_listado=col.get("compañia", col.get("compañía", "")),
                moneda=col.get("moneda", ""),
                importe=_numero(col.get("importe", "")),
                estado=col.get("estado", ""),
                coloreada=_es_coloreada(fila["fondo"]),
                editar_url=fila["editar"],
                liquidacion_url=fila["liquidacion"],
            )
        )
    return filas


def _misma_moneda(moneda_fila: str, moneda: str | None) -> bool:
    if not moneda:
        return True
    dolares = lambda texto: "$" in texto or "US" in texto.upper() or "DOL" in texto.upper()
    return dolares(moneda_fila) == dolares(moneda)


def _compania_del_formulario(page, factura: FacturaComision) -> str | None:
    if factura.editar_url:
        page.goto(factura.editar_url, wait_until="domcontentloaded", timeout=60000)
    elif factura.liquidacion_url:
        page.goto(factura.liquidacion_url, wait_until="domcontentloaded", timeout=60000)
        page.locator("a, button").filter(has_text=re.compile(r"Actualizar\s+Factura", re.I)).first.click()
        page.wait_for_load_state("domcontentloaded")
    else:
        return None

    page.locator("label").first.wait_for(state="attached", timeout=15000)
    return page.evaluate(
        """() => {
            for (const label of document.querySelectorAll('label')) {
                const nombre = (label.innerText || '').replace('*', '').trim().toLowerCase();
                if (!nombre.startsWith('compa')) continue;
                let campo = label.htmlFor ? document.getElementById(label.htmlFor) : null;
                if (!campo) {
                    const grupo = label.closest('.form-group, .row, div');
                    campo = grupo ? grupo.querySelector('select, input:not([type=hidden])') : null;
                }
                if (!campo) continue;
                if (campo.tagName === 'SELECT' && campo.selectedIndex >= 0) {
                    return campo.options[campo.selectedIndex].text.trim();
                }
                return (campo.value || '').trim();
            }
            return null;
        }"""
    )


def compania_desde_factura(
    page,
    importe: float,
    moneda: str | None = None,
) -> tuple[str | None, str | None, list[str]]:
    """Devuelve (compañía, factura, avisos).

    Solo acepta una factura PENDIENTE (fila coloreada) con ese importe. Si hay
    varias o ninguna, no adivina: devuelve compañía None y explica en avisos.
    """
    avisos: list[str] = []
    importe = round(float(importe), 2)
    logger.info(f"Buscando en Factura Comisiones la factura pendiente de {importe:.2f}...")

    _ir_al_listado(page)
    _buscar(page, f"{importe:.2f}")
    filas = _leer_filas(page)

    candidatas = [
        fila for fila in filas
        if fila.importe == importe and fila.pendiente and _misma_moneda(fila.moneda, moneda)
    ]
    coloreadas = [fila for fila in candidatas if fila.coloreada]
    if coloreadas:
        candidatas = coloreadas
    elif candidatas:
        logger.warning("La factura está PENDIENTE pero no se pudo comprobar el color de la fila.")

    if not candidatas:
        avisos.append(f"No se encontró una factura PENDIENTE de {importe:.2f} en Factura Comisiones.")
        logger.warning(avisos[-1])
        return None, None, avisos
    if len(candidatas) > 1:
        numeros = ", ".join(fila.factura for fila in candidatas)
        avisos.append(f"Hay varias facturas pendientes de {importe:.2f} ({numeros}); elige la compañía.")
        logger.warning(avisos[-1])
        return None, None, avisos

    factura = candidatas[0]
    compania = _compania_del_formulario(page, factura) or None
    if compania:
        logger.success(f"Factura {factura.factura}: compañía {compania}")
    else:
        avisos.append(f"No se pudo leer la compañía de la factura {factura.factura}.")
        logger.warning(avisos[-1])
    return compania, factura.factura, avisos
