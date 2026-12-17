from __future__ import annotations

from time import perf_counter
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from app.core.logger import logger


class AvisoPolizaAmbiguaError(RuntimeError):
    """NetPolizas devolvió más de una póliza compatible y no es seguro elegir una."""


@dataclass(frozen=True)
class CriteriosPolizaAviso:
    poliza: str | None = None
    compania: str | None = None
    ramo: str | None = None
    producto: str | None = None
    cliente: str | None = None
    vigencia_inicio: str | None = None
    vigencia_fin: str | None = None
    preferir_vigencia_reciente: bool = False


def _texto_base(valor: Any) -> str:
    texto = "" if valor is None else str(valor)
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    texto = texto.upper().replace("\xa0", " ")
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto


def _solo_alfanum(valor: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", _texto_base(valor))


def _normalizar_fecha(valor: Any) -> str | None:
    texto = _texto_base(valor)
    match = re.search(r"(?<!\d)(\d{1,2})[\-/](\d{1,2})[\-/](\d{2,4})(?!\d)", texto)
    if not match:
        return None
    dia, mes, anio = match.groups()
    if len(anio) == 2:
        anio = f"20{anio}"
    return f"{int(dia):02d}/{int(mes):02d}/{anio}"


def _canon_compania(valor: Any) -> str | None:
    texto = _texto_base(valor)
    if not texto:
        return None

    if "PACIFICO" in texto:
        return "PACIFICO EPS" if "EPS" in texto else "PACIFICO SEGUROS"
    if "MAPFRE" in texto:
        if "EPS" in texto:
            return "MAPFRE EPS"
        if "VIDA" in texto:
            return "MAPFRE VIDA"
        return "MAPFRE PERU"
    if "RIMAC" in texto:
        return "RIMAC EPS" if "EPS" in texto else "RIMAC SEGUROS"
    if "SANITAS" in texto:
        return "SANITAS EPS"
    if "PROTECTA" in texto:
        return "PROTECTA"
    return re.sub(r"[^A-Z0-9]", "", texto)


def _canon_ramo(valor: Any) -> str | None:
    texto = _texto_base(valor)
    if not texto:
        return None
    compacto = re.sub(r"[^A-Z0-9]", "", texto)
    if compacto.startswith("SCT"):
        return "SCTR"
    if "VIDA" in texto and "LEY" in texto:
        return "VIDA LEY"
    return compacto


def _canon_producto(valor: Any) -> str | None:
    texto = _texto_base(valor)
    if not texto:
        return None
    if "PENSION" in texto:
        return "PENSION"
    if "SALUD" in texto:
        return "SALUD"
    if "EMPLEADO" in texto:
        return "EMPLEADOS"
    if "OBRERO" in texto:
        return "OBREROS"
    return re.sub(r"[^A-Z0-9]", "", texto)


def _contiene_poliza_exacta(texto_fila: str, poliza: str | None) -> bool:
    if not poliza:
        return True
    objetivo = _solo_alfanum(poliza)
    if not objetivo:
        return True

    # Primero se intenta por tokens visibles para impedir que 123 coincida con 1234.
    tokens = [_solo_alfanum(token) for token in re.findall(r"[A-Z0-9][A-Z0-9./_-]*", _texto_base(texto_fila))]
    if objetivo in tokens:
        return True

    # Algunos HTML separan visualmente el valor con espacios. En ese caso solo
    # se admite una coincidencia delimitada por caracteres no alfanuméricos.
    texto = _texto_base(texto_fila)
    patron = rf"(?<![A-Z0-9]){re.escape(_texto_base(poliza))}(?![A-Z0-9])"
    return re.search(patron, texto) is not None


def _fila_coincide_compania(texto: str, compania: str | None) -> bool:
    esperado = _canon_compania(compania)
    if not esperado:
        return True
    return _canon_compania(texto) == esperado


def _fila_coincide_ramo(texto: str, ramo: str | None) -> bool:
    esperado = _canon_ramo(ramo)
    if not esperado:
        return True
    texto_norm = _texto_base(texto)
    if esperado == "SCTR":
        return bool(re.search(r"\bSCT(?:R)?\b", texto_norm))
    if esperado == "VIDA LEY":
        return "VIDA" in texto_norm and "LEY" in texto_norm
    return esperado in re.sub(r"[^A-Z0-9]", "", texto_norm)


def _fila_coincide_producto(texto: str, producto: str | None) -> bool:
    esperado = _canon_producto(producto)
    if not esperado:
        return True
    return esperado in _canon_producto(texto) if _canon_producto(texto) else False




def _fila_coincide_cliente(texto: str, cliente: str | None) -> bool:
    if not cliente:
        return True
    esperado = _texto_base(cliente)
    tokens = re.findall(r"[A-Z0-9]+", esperado)
    if not tokens:
        return True
    # La Positiva puede truncar nombres; 2-3 primeras palabras son apoyo seguro
    # únicamente para desempatar filas que ya coinciden en póliza/compañía OwO
    prefijo = " ".join(tokens[:3])
    fila_tokens = " ".join(re.findall(r"[A-Z0-9]+", _texto_base(texto)))
    return prefijo in fila_tokens

def _fila_coincide_fecha(texto: str, fecha: str | None) -> bool:
    esperado = _normalizar_fecha(fecha)
    if not esperado:
        return True
    fechas = {
        f"{int(d):02d}/{int(m):02d}/{('20' + y) if len(y) == 2 else y}"
        for d, m, y in re.findall(r"(?<!\d)(\d{1,2})[\-/](\d{1,2})[\-/](\d{2,4})(?!\d)", texto)
    }
    return esperado in fechas




def _extraer_fechas_fila(texto: str) -> list[tuple[int, int, int]]:
    fechas: list[tuple[int, int, int]] = []
    for d, m, y in re.findall(r"(?<!\d)(\d{1,2})[\-/](\d{1,2})[\-/](\d{2,4})(?!\d)", texto):
        anio = int(f"20{y}") if len(y) == 2 else int(y)
        try:
            fechas.append((anio, int(m), int(d)))
        except ValueError:
            continue
    return fechas


def _desambiguar_por_vigencia_reciente(
    candidatos: list[dict[str, Any]],
    vigencia_inicio: str | None,
) -> list[dict[str, Any]]:
    """Desempata pólizas repetidas usando primero el año del PDF y luego la vigencia más reciente."""
    if len(candidatos) <= 1:
        return candidatos

    fecha_pdf = _normalizar_fecha(vigencia_inicio)
    anio_pdf: int | None = None
    if fecha_pdf:
        try:
            anio_pdf = int(fecha_pdf.rsplit("/", 1)[-1])
        except (TypeError, ValueError):
            anio_pdf = None

    enriquecidos: list[tuple[dict[str, Any], list[tuple[int, int, int]]]] = []
    for item in candidatos:
        fechas = _extraer_fechas_fila(item["texto"])
        enriquecidos.append((item, fechas))

    # Si el PDF indica 2026, no escoger una vigencia 2023 salvo que no exista
    # ningún candidato del mismo año. Esto evita depender del año del sistema.
    if anio_pdf is not None:
        mismo_anio = [
            item
            for item, fechas in enriquecidos
            if any(fecha[0] == anio_pdf for fecha in fechas)
        ]
        if len(mismo_anio) == 1:
            logger.info(
                f"Desambiguación por año de vigencia del PDF ({anio_pdf}): "
                f"{len(candidatos)} -> 1 candidato."
            )
            return mismo_anio
        if mismo_anio:
            candidatos = mismo_anio
            enriquecidos = [
                (item, fechas) for item, fechas in enriquecidos if item in mismo_anio
            ]

    # Último desempate: fecha visible más reciente de la fila. Normalmente la
    # primera fecha es inicio y la segunda término; tomar el mínimo de ambas
    # representa el inicio de vigencia y permite comparar 2023 vs 2026.
    puntuados: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    for item, fechas in enriquecidos:
        if fechas:
            inicio_estimado = min(fechas)
            puntuados.append((inicio_estimado, item))

    if not puntuados:
        return candidatos

    mejor_fecha = max(fecha for fecha, _ in puntuados)
    mejores = [item for fecha, item in puntuados if fecha == mejor_fecha]
    if len(mejores) == 1:
        logger.info(
            "Desambiguación por vigencia más reciente: "
            f"{len(candidatos)} -> 1 candidato (inicio estimado "
            f"{mejor_fecha[2]:02d}/{mejor_fecha[1]:02d}/{mejor_fecha[0]})."
        )
        return mejores

    return candidatos


def _criterio_desambiguar(candidatos: list[dict[str, Any]], nombre: str, predicate) -> list[dict[str, Any]]:
    """Aplica un criterio solo para desambiguar; nunca inventa una coincidencia."""
    if len(candidatos) <= 1:
        return candidatos

    filtrados = [item for item in candidatos if predicate(item["texto"])]
    if filtrados:
        logger.info(
            f"Desambiguación de aviso por {nombre}: {len(candidatos)} -> {len(filtrados)} candidato(s)."
        )
        return filtrados
    return candidatos


def buscar_aviso_y_abrir_primas(
    page,
    aviso: str,
    *,
    poliza: str | None = None,
    compania: str | None = None,
    ramo: str | None = None,
    producto: str | None = None,
    cliente: str | None = None,
    vigencia_inicio: str | None = None,
    vigencia_fin: str | None = None,
    preferir_vigencia_reciente: bool = False,
) -> bool:
    """
    Busca un aviso de cobranza y abre el botón Primas de la póliza correcta.

    Regla de selección:
    1. Póliza exacta (fuente PDF cuando el workflow la proporciona).
    2. Si la póliza está repetida: compañía.
    3. Ramo y producto.
    4. Vigencia inicio y fin.

    Nunca se usa `.first` cuando existen varias filas. Si después de aplicar los
    datos disponibles todavía quedan dos o más candidatas, se lanza una
    excepción segura para impedir subir un PDF a una póliza equivocada.
    """
    criterios = CriteriosPolizaAviso(
        poliza=poliza,
        compania=compania,
        ramo=ramo,
        producto=producto,
        cliente=cliente,
        vigencia_inicio=vigencia_inicio,
        vigencia_fin=vigencia_fin,
        preferir_vigencia_reciente=preferir_vigencia_reciente,
    )

    logger.info(
        f"Buscando aviso de cobranza: {aviso} | póliza={criterios.poliza} | "
        f"compañía={criterios.compania} | ramo={criterios.ramo} | "
        f"producto={criterios.producto} | cliente={criterios.cliente} | "
        f"vigencia={criterios.vigencia_inicio}-{criterios.vigencia_fin}"
    )

    perf_busqueda = perf_counter()
    page.get_by_role("link", name="Aviso de Cobranza").click()
    page.locator("#aviso_cob").fill(aviso)
    page.locator("#search2").locator('input[type="submit"][value="Buscar"]').click()
    page.wait_for_load_state("networkidle")
    logger.info(f"[PERF] Aviso {aviso} - búsqueda NetPólizas: {perf_counter() - perf_busqueda:.2f}s")

    try:
        perf_seleccion = perf_counter()
        # La relación correcta sigue siendo fila -> botón Primas de esa misma fila.
        # Optimización conservadora: en vez de recorrer TODAS las filas de la página
        # y consultar Playwright varias veces por cada una, limitamos el recorrido a
        # filas que realmente contienen un enlace cuyo texto incluye "Primas".
        # No cambia ningún criterio de selección/desambiguación posterior.
        perf_filas = perf_counter()
        enlace_primas = page.locator("a").filter(has_text="Primas")
        filas = page.locator("tr").filter(has=enlace_primas)
        total_filas = filas.count()
        candidatos: list[dict[str, Any]] = []

        for index in range(total_filas):
            fila = filas.nth(index)
            primas = fila.locator("a").filter(has_text="Primas").first
            texto = fila.inner_text().strip()
            candidatos.append({"fila": fila, "primas": primas, "texto": texto, "index": index})

        logger.info(
            f"[PERF] Aviso {aviso} - leer filas candidatas: "
            f"{perf_counter() - perf_filas:.2f}s | filas={total_filas}"
        )

        if not candidatos:
            logger.warning(f"No apareció botón Primas para el aviso: {aviso}")
            return False

        logger.info(f"NetPolizas devolvió {len(candidatos)} fila(s) con Primas para el aviso {aviso}.")

        # La póliza es el identificador principal. Si se proporcionó desde PDF,
        # jamás se elige una fila con otra póliza.
        if criterios.poliza:
            por_poliza = [
                item for item in candidatos
                if _contiene_poliza_exacta(item["texto"], criterios.poliza)
            ]
            if not por_poliza:
                logger.warning(
                    f"El aviso {aviso} existe, pero ninguna fila corresponde a la póliza esperada {criterios.poliza}."
                )
                return False
            candidatos = por_poliza
            logger.info(
                f"Coincidencia por póliza exacta {criterios.poliza}: {len(candidatos)} candidato(s)."
            )

        # Si la póliza ya identifica una sola fila, no es necesario depender de
        # campos secundarios que pueden venir abreviados en NetPolizas.
        if len(candidatos) > 1:
            if criterios.compania:
                candidatos = _criterio_desambiguar(
                    candidatos,
                    "compañía",
                    lambda texto: _fila_coincide_compania(texto, criterios.compania),
                )
            if criterios.ramo:
                candidatos = _criterio_desambiguar(
                    candidatos,
                    "ramo",
                    lambda texto: _fila_coincide_ramo(texto, criterios.ramo),
                )
            if criterios.producto:
                candidatos = _criterio_desambiguar(
                    candidatos,
                    "producto",
                    lambda texto: _fila_coincide_producto(texto, criterios.producto),
                )
            if criterios.cliente:
                candidatos = _criterio_desambiguar(
                    candidatos,
                    "cliente",
                    lambda texto: _fila_coincide_cliente(texto, criterios.cliente),
                )
            if criterios.vigencia_inicio:
                candidatos = _criterio_desambiguar(
                    candidatos,
                    "vigencia inicio",
                    lambda texto: _fila_coincide_fecha(texto, criterios.vigencia_inicio),
                )
            if criterios.vigencia_fin:
                candidatos = _criterio_desambiguar(
                    candidatos,
                    "vigencia fin",
                    lambda texto: _fila_coincide_fecha(texto, criterios.vigencia_fin),
                )

        if len(candidatos) > 1 and criterios.preferir_vigencia_reciente:
            candidatos = _desambiguar_por_vigencia_reciente(
                candidatos,
                criterios.vigencia_inicio,
            )

        if len(candidatos) != 1:
            detalle = " || ".join(item["texto"][:300] for item in candidatos)
            logger.error(
                f"Selección ambigua para aviso {aviso}, póliza={criterios.poliza}. "
                f"Quedan {len(candidatos)} filas compatibles. No se abrirá Primas. Filas: {detalle}"
            )
            raise AvisoPolizaAmbiguaError(
                f"El aviso {aviso} tiene {len(candidatos)} pólizas compatibles en NetPolizas. "
                "No se puede seleccionar Primas de forma segura."
            )

        seleccionado = candidatos[0]
        logger.info(
            f"[PERF] Aviso {aviso} - selección/validación fila: "
            f"{perf_counter() - perf_seleccion:.2f}s"
        )
        logger.info(f"Fila NetPolizas seleccionada para aviso {aviso}: {seleccionado['texto']}")
        perf_primas = perf_counter()
        seleccionado["primas"].click()
        page.wait_for_load_state("networkidle")
        logger.info(f"[PERF] Aviso {aviso} - abrir Primas: {perf_counter() - perf_primas:.2f}s")

        logger.success(
            f"Aviso encontrado y módulo Primas correcto abierto: aviso={aviso} | póliza={criterios.poliza or 'N/D'}"
        )
        return True

    except AvisoPolizaAmbiguaError:
        raise
    except Exception as error:
        logger.warning(f"No se pudo abrir Primas para el aviso {aviso}: {error}")
        return False
