"""Lectura genérica de PDFs de liquidación de comisiones (Factura Comisiones del NET).

Cada compañía usa un formato de tabla distinto (Pacífico, Protecta Vida Ley,
RIMAC EPS, MAPFRE...). En vez de un patrón de texto por formato, se ubica la
fila de encabezados de la tabla y se asigna cada carácter del PDF a la columna
que le corresponde según su posición horizontal. Así se conservan las columnas
aunque el texto copiado normalmente salga todo en una sola línea.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

from app.core.logger import logger


# Palabras que aparecen en encabezados de tablas de liquidación.
_HEADER_TOKENS = {
    "poliza", "contrato", "aviso", "avcob", "av.cob", "cobranza", "documento",
    "doc.sunat", "doc.legal", "doc", "recibo", "factura", "prima", "neta",
    "afecta", "comercial", "total", "comision", "comisión", "%com.", "%comision",
    "importe", "monto", "fecha", "cliente", "contratante", "ramo", "ram", "prod",
    "prod.", "producto", "tipo", "estado", "vigencia", "concepto", "f.pago",
    "identificacion", "porcent.", "movimiento", "pago", "igv", "compania", "it",
    "it.", "nro", "nro.", "%", "neta", "av.cob", "doc.", "referido", "nombre",
    "inicio", "de", "%comision", "com.",
}

# Líneas que no son registros (subtotales, totales, pies de página).
_SKIP_LINE = re.compile(
    r"^\s*(sub\s*total|total|saldo|monto\s+imponible|impuesto|igv|i\.g\.v|neto\s+a\s+pagar|"
    r"retenci|ajustes|anticipos|leyenda|p[aá]g(ina)?\.?\s|ct\s+cancelado|dp\s+devoluci|ac\s+anulado)",
    re.IGNORECASE,
)

# Columnas que identifican un registro: una línea con 5+ dígitos aquí abre una fila.
_ANCHOR_LABELS = ("poliza", "contrato", "avcob", "aviso", "recibo", "documento", "factura")

_COMPANIAS = [
    ("RIMAC", r"R[IÍ]MAC"),
    ("PACIFICO", r"PAC[IÍ]FICO"),
    ("PROTECTA", r"PROTECTA"),
    ("MAPFRE", r"MAPFRE"),
    ("SANITAS", r"SANITAS"),
    ("LA POSITIVA", r"LA\s+POSITIVA"),
    ("QUALITAS", r"QU[AÁ]LITAS"),
]


@dataclass
class TablaLiquidacion:
    pagina: int
    columnas: list[str]
    filas: list[list[str]] = field(default_factory=list)


@dataclass
class LiquidacionComisiones:
    archivo: str
    compania: str | None
    factura: str | None
    numero_liquidacion: str | None
    fecha_emision: str | None
    moneda: str | None
    subtotal: str | None
    igv: str | None
    total: str | None
    tablas: list[TablaLiquidacion]
    texto: str
    # Respaldo cuando no se ubica la tabla (formato con palabras pegadas).
    texto_registros: str = ""


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto)
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return sin_tildes.lower().strip()


def _limpiar(texto: str) -> str:
    return re.sub(r"\s+", " ", texto.replace("(cid:9)", " ")).strip()


def _agrupar_por_linea(items: list[dict], tolerancia: float = 2.5) -> list[list[dict]]:
    lineas: list[list[dict]] = []
    for item in sorted(items, key=lambda i: (round(i["top"], 1), i["x0"])):
        if lineas and abs(lineas[-1][0]["top"] - item["top"]) <= tolerancia:
            lineas[-1].append(item)
        else:
            lineas.append([item])
    return [sorted(linea, key=lambda i: i["x0"]) for linea in lineas]


def _es_linea_encabezado(palabras: list[dict]) -> bool:
    tokens = {_normalizar(p["text"]) for p in palabras}
    return len(tokens & _HEADER_TOKENS) >= 4


def _columnas_desde_encabezado(palabras: list[dict]) -> list[dict]:
    """Agrupa las palabras del encabezado en columnas por cercanía horizontal."""
    columnas: list[dict] = []
    for palabra in sorted(palabras, key=lambda p: p["x0"]):
        destino = None
        for col in columnas:
            solapa = palabra["x0"] <= col["x1"] + 1 and palabra["x1"] >= col["x0"] - 1
            misma_linea_cerca = (
                abs(palabra["top"] - col["ultimo_top"]) <= 2.5
                and 0 <= palabra["x0"] - col["ultimo_x1"] <= 4.5
            )
            if solapa or misma_linea_cerca:
                destino = col
                break
        if destino is None:
            columnas.append({
                "x0": palabra["x0"], "x1": palabra["x1"], "palabras": [palabra],
                "ultimo_top": palabra["top"], "ultimo_x1": palabra["x1"],
            })
        else:
            destino["x0"] = min(destino["x0"], palabra["x0"])
            destino["x1"] = max(destino["x1"], palabra["x1"])
            destino["palabras"].append(palabra)
            destino["ultimo_top"] = palabra["top"]
            destino["ultimo_x1"] = palabra["x1"]

    for col in columnas:
        ordenadas = sorted(col["palabras"], key=lambda p: (round(p["top"]), p["x0"]))
        col["nombre"] = _limpiar(" ".join(p["text"] for p in ordenadas))
        col["clave"] = _normalizar(col["nombre"]).replace(" ", "")
    return sorted(columnas, key=lambda c: c["x0"])


def _limites(columnas: list[dict]) -> list[float]:
    """Fronteras entre columnas: punto medio entre un encabezado y el siguiente."""
    return [(a["x1"] + b["x0"]) / 2 for a, b in zip(columnas, columnas[1:])]


def _columna_en(x: float, limites: list[float]) -> int:
    for i, limite in enumerate(limites):
        if x < limite:
            return i
    return len(limites)


_NUMERICO = re.compile(r"^[-(]?(S/|US\$|\$)?\s*-?[\d.,%()/ -]+$")


_MONEDA = re.compile(r"^(S/\.?|US\$|\$)$")


def _columna_por_solape(x0: float, x1: float, limites: list[float]) -> int:
    """Columna cuya franja (entre fronteras) cubre más del texto."""
    bordes = [float("-inf"), *limites, float("inf")]
    solapes = [min(x1, bordes[i + 1]) - max(x0, bordes[i]) for i in range(len(bordes) - 1)]
    return max(range(len(solapes)), key=lambda i: solapes[i])


def _columna_para_frase(frase: dict, columnas: list[dict], limites: list[float]) -> int:
    texto = frase["text"]
    # Montos alineados a la derecha bajo su encabezado (las fechas se tratan como texto).
    if _NUMERICO.match(texto) and not re.search(r"\d/\d", texto):
        candidata = _columna_en(frase["x1"] - 0.5, limites)
        if frase["x1"] <= columnas[candidata]["x1"] + 6:
            return candidata
    # Texto: es de la columna cuyo encabezado cubre más (en empate, la de la izquierda).
    # Un nombre largo de MAPFRE cubre "Cliente", "Nro. Referido" y "Nombre Ramo"
    # completos y se queda en "Cliente"; un nombre de Pacífico que apenas roza "Doc"
    # pero cubre "Concepto" entero se queda en "Concepto".
    mejor, mejor_cobertura = None, 0.0
    for i, col in enumerate(columnas):
        ancho = max(col["x1"] - col["x0"], 1.0)
        cubierto = min(frase["x1"], col["x1"]) - max(frase["x0"], col["x0"])
        cobertura = max(0.0, cubierto) / ancho
        if cobertura > mejor_cobertura + 0.05:
            mejor, mejor_cobertura = i, cobertura
    if mejor is not None:
        return mejor
    # Si no cubre ningún encabezado (texto entre dos columnas), manda el solape.
    return _columna_por_solape(frase["x0"], frase["x1"], limites)


def _texto_de_chars(chars: list[dict]) -> str:
    partes: list[str] = []
    anterior = None
    for ch in sorted(chars, key=lambda c: c["x0"]):
        if anterior is not None and ch["x0"] - anterior["x1"] > max(1.2, ch.get("size", 8) * 0.18):
            partes.append(" ")
        partes.append(ch["text"])
        anterior = ch
    return _limpiar("".join(partes))


def _separar_palabra_mixta(
    palabra: list[dict], limites: list[float]
) -> list[tuple[list[dict], bool]] | None:
    """Separa "palabras" que en realidad son dos columnas pegadas o superpuestas.

    - Pegadas (MAPFRE "PERU7491825300705EMPRESA"): pocos tramos letra/dígito,
      se corta en cada cambio.
    - Superpuestas ("1E2M3P4R5E6S7A8S9" = "EMPRESAS" encima de "749182536"): muchos
      tramos alternados; se separan los dígitos de las letras.
    Una palabra que cabe en una sola columna (RIMAC "00E0098311") no se toca.
    Devuelve (caracteres, es_número_separado) por pieza.
    """
    texto = "".join(c["text"] for c in palabra)
    if not (re.search(r"[A-Za-z]", texto) and len(re.sub(r"\D", "", texto)) >= 5):
        return None
    if re.match(r"^[A-Z]{1,4}\d{0,3}-", texto):  # códigos como F014-718041, EPS-0076
        return None
    tramos: list[list[dict]] = []
    for c in palabra:
        es_digito = c["text"].isdigit()
        if tramos and tramos[-1][-1]["text"].isdigit() == es_digito:
            tramos[-1].append(c)
        else:
            tramos.append([c])

    columnas = {_columna_en((c["x0"] + c["x1"]) / 2, limites) for c in palabra}
    # Número largo pegado al texto que sigue (MAPFRE "2704200093913A A ODONTOLIFE"):
    # se separa aunque caiga en la misma columna. "E0098311" (letra primero) no.
    numero_pegado = tramos[0][0]["text"].isdigit() and len(tramos[0]) >= 8 and len(tramos) == 2
    if len(columnas) < 2 and not numero_pegado:
        return None
    if len(tramos) <= 3:
        # Una o dos letras ENTRE dígitos es un código (RIMAC "00E0098311"), no dos columnas.
        # "2704200093913A" (póliza MAPFRE pegada a "A A ODONTOLIFE") sí se separa.
        es_codigo = (
            len(tramos) == 3
            and tramos[0][0]["text"].isdigit()
            and tramos[2][0]["text"].isdigit()
            and len(tramos[1]) <= 2
        )
        if es_codigo:
            return None
        return [(tramo, tramo[0]["text"].isdigit()) for tramo in tramos]
    digitos = [c for c in palabra if c["text"].isdigit()]
    letras = [c for c in palabra if not c["text"].isdigit()]
    return [(letras, True), (digitos, True)]


def _tramos_por_escritura(chars: list[dict]) -> list[list[dict]] | None:
    """Separa la línea en los textos tal como el PDF los escribió.

    En MAPFRE el nombre completo del cliente está escrito encima de "Nombre Ramo":
    ordenadas por posición las letras se intercalan ("SERVICIOS GVEIDNAE..."), pero
    en el orden de escritura cada texto está completo. Un tramo sigue mientras la
    letra siguiente avance a la derecha sin un salto grande.
    Devuelve None si el PDF escribe letras sueltas sin un orden útil.
    """
    if not chars or "_orden" not in chars[0]:
        return None
    tramos: list[list[dict]] = []
    for ch in sorted(chars, key=lambda c: c["_orden"]):
        if tramos:
            anterior = tramos[-1][-1]
            avanza = ch["x0"] >= anterior["x0"] - 0.5
            cerca = ch["x0"] - anterior["x1"] <= ch.get("size", 8) * 1.2
            if avanza and cerca:
                tramos[-1].append(ch)
                continue
        tramos.append([ch])
    if len(chars) / len(tramos) < 2:
        return None
    return tramos


def _frases_de_linea(chars: list[dict], limites: list[float]) -> list[dict]:
    """Frases de una línea, leyendo cada texto completo aunque esté encimado a otro."""
    tramos = _tramos_por_escritura(chars)
    if tramos is None:
        return _frases_de_chars(chars, limites)

    frases = [frase for tramo in tramos for frase in _frases_de_chars(tramo, limites)]
    # Une frases vecinas de textos distintos (ej. "S/" y "94,40" escritos por separado).
    # Los textos encimados se pisan (distancia negativa) y nunca se unen.
    unidas: list[dict] = []
    for frase in sorted(frases, key=lambda f: f["x0"]):
        if unidas and _se_unen(unidas[-1], frase):
            unidas[-1]["text"] = f'{unidas[-1]["text"]} {frase["text"]}'
            unidas[-1]["x1"] = frase["x1"]
        else:
            unidas.append(dict(frase))
    return unidas


def _se_unen(anterior: dict, frase: dict) -> bool:
    if anterior["separada"] or frase["separada"] or not 0 <= frase["x0"] - anterior["x1"] <= 4.5:
        return False
    ambos_texto = not _NUMERICO.match(frase["text"]) and not _NUMERICO.match(anterior["text"])
    moneda_y_monto = bool(_MONEDA.match(anterior["text"])) and bool(_NUMERICO.match(frase["text"]))
    return ambos_texto or moneda_y_monto


def _frases_de_chars(chars: list[dict], limites: list[float]) -> list[dict]:
    """Une caracteres en frases: palabras de un mismo texto o "S/" + monto."""
    palabras: list[list[dict]] = []
    for ch in sorted(chars, key=lambda c: c["x0"]):
        if palabras and ch["x0"] - palabras[-1][-1]["x1"] <= max(1.2, ch.get("size", 8) * 0.18):
            palabras[-1].append(ch)
        else:
            palabras.append([ch])

    piezas: list[tuple[list[dict], bool]] = []
    for palabra in palabras:
        separadas = _separar_palabra_mixta(palabra, limites)
        if separadas:
            piezas.extend((pieza, aislada) for pieza, aislada in separadas if pieza)
        else:
            piezas.append((palabra, False))

    frases: list[dict] = []
    for pieza, separada in piezas:
        frase = {
            "text": _texto_de_chars(pieza),
            "x0": min(c["x0"] for c in pieza),
            "x1": max(c["x1"] for c in pieza),
            "separada": separada,
        }
        if frases and _se_unen(frases[-1], frase):
            frases[-1]["text"] = f'{frases[-1]["text"]} {frase["text"]}'
            frases[-1]["x1"] = frase["x1"]
            continue
        frases.append(frase)
    return frases


def _texto_linea_palabras(linea: list[dict]) -> str:
    return _limpiar(" ".join(p["text"] for p in linea))


def _extraer_tablas_pagina(page, numero: int, contexto: dict | None = None) -> list[TablaLiquidacion]:
    """contexto: guarda las columnas de la última tabla para las páginas que
    siguen sin repetir el encabezado (Protecta Vida Ley)."""
    contexto = {} if contexto is None else contexto
    page = page.dedupe_chars()
    palabras = page.extract_words(keep_blank_chars=False, use_text_flow=False)
    lineas_palabras = _agrupar_por_linea(palabras)

    indice_encabezado = next(
        (i for i, linea in enumerate(lineas_palabras) if _es_linea_encabezado(linea)),
        None,
    )
    if indice_encabezado is None:
        return _extraer_tabla_continuacion(page, numero, lineas_palabras, contexto)

    # El encabezado puede ocupar 2-3 líneas (ej. "Prima / Total", "NRO. / POLIZA").
    inicio = indice_encabezado
    if inicio > 0 and lineas_palabras[inicio][0]["top"] - lineas_palabras[inicio - 1][0]["top"] <= 13:
        anterior = lineas_palabras[inicio - 1]
        if any(_normalizar(p["text"]) in _HEADER_TOKENS for p in anterior):
            inicio -= 1
    fin = indice_encabezado
    while fin + 1 < len(lineas_palabras):
        siguiente = lineas_palabras[fin + 1]
        cerca = siguiente[0]["top"] - lineas_palabras[fin][0]["top"] <= 18
        tokens = [_normalizar(p["text"]).replace("(cid:9)", "") for p in siguiente]
        de_encabezado = sum(t in _HEADER_TOKENS for t in tokens)
        if cerca and not any(re.search(r"\d", t) for t in tokens) and de_encabezado * 2 >= len(tokens):
            fin += 1
        else:
            break

    palabras_encabezado = [p for linea in lineas_palabras[inicio:fin + 1] for p in linea]
    columnas = _columnas_desde_encabezado(palabras_encabezado)
    if len(columnas) < 3:
        return []
    limite_encabezado = max(p["bottom"] for p in palabras_encabezado)
    contexto["columnas"] = columnas
    contexto["cabecera_pagina"] = {_texto_linea_palabras(linea) for linea in lineas_palabras[:inicio]}
    return _filas_de_tabla(page, numero, columnas, limite_encabezado)


def _extraer_tabla_continuacion(page, numero: int, lineas_palabras, contexto: dict) -> list[TablaLiquidacion]:
    """Página sin encabezado de tabla: si repite la cabecera de la página
    anterior ("Número de Lote ...") se leen sus filas con las mismas columnas."""
    columnas = contexto.get("columnas")
    cabecera = contexto.get("cabecera_pagina") or set()
    if not columnas or not cabecera:
        return []
    repetidas = [linea for linea in lineas_palabras if _texto_linea_palabras(linea) in cabecera]
    if not repetidas:
        return []
    limite = max(p["bottom"] for linea in repetidas for p in linea)
    return _filas_de_tabla(page, numero, columnas, limite)


def _filas_de_tabla(page, numero: int, columnas: list[dict], limite_encabezado: float) -> list[TablaLiquidacion]:
    limites = _limites(columnas)

    # "(cid:9)" son tabulaciones que algunos PDF (Pacífico Vida) escriben como glifo.
    # Se guarda el orden de escritura de cada letra para separar textos encimados.
    chars = [
        dict(c, _orden=orden) for orden, c in enumerate(page.chars)
        if c["top"] > limite_encabezado + 0.5
        and c["text"].strip()
        and not c["text"].startswith("(cid:")
    ]
    lineas = []
    for linea_chars in _agrupar_por_linea(chars):
        celdas: dict[int, list[str]] = {}
        for frase in _frases_de_linea(linea_chars, limites):
            if frase["text"]:
                celdas.setdefault(_columna_para_frase(frase, columnas, limites), []).append(frase["text"])
        valores = {i: _limpiar(" ".join(textos)) for i, textos in celdas.items()}
        texto_linea = _limpiar(" ".join(valores[i] for i in sorted(valores)))
        lineas.append({"top": linea_chars[0]["top"], "valores": valores, "texto": texto_linea})

    indices_ancla = [
        i for i, col in enumerate(columnas)
        if any(etiqueta in col["clave"] for etiqueta in _ANCHOR_LABELS)
    ]

    def es_ancla(linea) -> bool:
        return any(len(re.sub(r"\D", "", linea["valores"].get(i, ""))) >= 5 for i in indices_ancla)

    def es_salto(linea) -> bool:
        return bool(_SKIP_LINE.search(linea["texto"]))

    anclas = [ln for ln in lineas if es_ancla(ln) and not es_salto(ln)]

    # Sanitas Potestativo / Plan Regular: el código se parte en dos renglones
    # ("EPS-" arriba y "00520524" abajo). El renglón de abajo completa el
    # registro de arriba; no es un registro nuevo.
    def continua_codigo(anterior, linea) -> bool:
        return linea["top"] - anterior["top"] <= 15 and any(
            re.search(r"[A-Za-z0-9]-$", anterior["valores"].get(i, ""))
            and re.match(r"\d{4,}", linea["valores"].get(i, ""))
            for i in indices_ancla
        )

    anclas = [
        ln for k, ln in enumerate(anclas)
        if k == 0 or not continua_codigo(anclas[k - 1], ln)
    ]
    if not anclas:
        return []
    saltos = [ln for ln in lineas if es_salto(ln)]

    filas_lineas: dict[int, list[dict]] = {id(a): [a] for a in anclas}
    ultima_ancla_top = anclas[-1]["top"]
    # Si la primera línea de datos ya es un registro, las filas empiezan arriba y lo
    # que sigue debajo (nombres largos en varias líneas) es del registro de arriba.
    # Si no (Protecta Vida Ley), el registro va centrado y manda la cercanía.
    filas_arriba = not any(
        ln["top"] < anclas[0]["top"] and not es_salto(ln) for ln in lineas
    )
    for linea in lineas:
        if linea in anclas or es_salto(linea):
            continue
        if filas_arriba:
            anteriores = [a for a in anclas if a["top"] < linea["top"]]
            if not anteriores:
                continue
            cercana = anteriores[-1]
            limite = 120
        else:
            cercana = min(anclas, key=lambda a: abs(a["top"] - linea["top"]))
            limite = 30
        distancia = abs(cercana["top"] - linea["top"])
        if distancia > limite or linea["top"] > ultima_ancla_top + limite:
            continue
        if saltos and min(abs(s["top"] - linea["top"]) for s in saltos) < distancia:
            continue
        filas_lineas[id(cercana)].append(linea)

    tabla = TablaLiquidacion(pagina=numero, columnas=[c["nombre"] for c in columnas])
    for ancla in anclas:
        partes = sorted(filas_lineas[id(ancla)], key=lambda ln: ln["top"])
        tabla.filas.append([
            _depurar_celda(col["clave"], _limpiar(" ".join(p["valores"].get(i, "") for p in partes)))
            for i, col in enumerate(columnas)
        ])
    return [tabla]


def _depurar_celda(clave: str, valor: str) -> str:
    """Quita texto de columnas vecinas que se desborda en celdas de fecha o número."""
    if "fecha" in clave or "f.pago" in clave:
        fechas = re.findall(r"\d{1,2}/\d{1,2}/\d{4}", valor)
        if fechas:
            return " ".join(fechas)
    if any(etiqueta in clave for etiqueta in ("recibo", "avcob", "aviso")):
        numeros = re.findall(r"\b\d{6,}\b", valor)
        if len(numeros) == 1 and re.search(r"[A-Za-z]{3,}", valor):
            return numeros[0]
    return valor


def texto_para_automatizador(liquidacion: LiquidacionComisiones) -> str:
    """Arma el texto que el usuario pegaría desde el PDF: una línea por registro.

    Las columnas de la tabla están en el mismo orden visual que el texto copiado,
    así que cada lector de compañía (ya probado con texto pegado) lo entiende igual.
    Se conserva la línea "Recibimos de ... (RUC ...)" porque Pacífico la usa para
    distinguir Seguros de EPS.
    """
    cabecera = [
        linea.strip()
        for linea in liquidacion.texto.splitlines()
        if re.search(r"Recibimos\s+de", linea, re.IGNORECASE)
    ]
    lineas = []
    for tabla in liquidacion.tablas:
        # MAPFRE: se entrega como tabla con tabulaciones y encabezados, que su lector
        # ya acepta; así no adivina dónde termina el cliente y empieza "Nombre Ramo".
        claves = {_normalizar(c).replace(" ", "") for c in tabla.columnas}
        if {"nombreramo", "nro.recibo"} <= claves:
            lineas.append("\t".join(tabla.columnas))
            lineas.extend("\t".join(fila) for fila in tabla.filas)
            continue
        for fila in tabla.filas:
            celdas = []
            for celda in fila:
                tokens = celda.split()
                # Letra suelta que se desbordó desde la columna vecina ("LQ-7399031847 M").
                if any(re.search(r"\d{5,}", t) for t in tokens):
                    tokens = [t for t in tokens if not re.fullmatch(r"[A-Za-z]", t)]
                if tokens:
                    celdas.append(" ".join(tokens))
            if celdas:
                linea = " ".join(celdas)
                # Sanitas Plan Regular: el "%)" baja al renglón de abajo y cae junto
                # al RUC: "(8.0 40877700088 %)" -> "(8.0 %) 40877700088".
                linea = re.sub(r"\(\s*([\d.,]+)\s+(\d{8,11})\s*%\s*\)", r"(\1 %) \2", linea)
                lineas.append(linea)
    if not lineas and liquidacion.texto_registros:
        return liquidacion.texto_registros
    return "\n".join(cabecera + lineas)


_INICIO_REGISTRO = re.compile(r"(?=\b\d{2}/\d{2}/\d{4}\s)")


def _texto_registros_por_lectura(pdf_path: Path) -> str:
    """Respaldo para el formato de Sanitas/Protecta SCTR con palabras pegadas.

    En ese PDF las letras no traen espacios y no se ubica el encabezado de la
    tabla. Leyendo el PDF en su orden de escritura sí salen las palabras
    separadas y cada registro completo: "18/11/2026 Proforma - Sanitas Perú
    S.A. PF- SCTR- 001095185 F002- 04285522 157.44 36.21 (23.00 %) RUC - ...".
    Se arma una línea por registro, igual que el texto que se pegaría.
    """
    from pypdf import PdfReader

    lineas: list[str] = []
    for pagina in PdfReader(str(pdf_path)).pages:
        texto = " ".join((pagina.extract_text() or "").split())
        texto = re.split(r"\s+TOTALES\b", texto, maxsplit=1)[0]
        for tramo in _INICIO_REGISTRO.split(texto):
            tramo = tramo.strip()
            # Solo los registros: empiezan con fecha y traen "(23.00 %)" y "RUC - ...".
            if not (re.match(r"\d{2}/\d{2}/\d{4}\s", tramo) and re.search(r"%\s*\)", tramo)
                    and re.search(r"\bRUC\s*-\s*\d{11}", tramo)):
                continue
            # "PF- SCTR- 001095185" -> "PF-SCTR-001095185" (solo códigos con número).
            tramo = re.sub(r"\b([A-Z0-9]{1,5})-\s+(?=(?:[A-Z]{1,5}-\s*)?\d{5,})", r"\1-", tramo)
            lineas.append(tramo)
    return "\n".join(lineas)


def _buscar(patron: str, texto: str) -> str | None:
    match = re.search(patron, texto, re.IGNORECASE)
    return _limpiar(match.group(1)) if match else None


def _detectar_compania(texto: str) -> str | None:
    # La dirección de la agente ("AV. MAR PACIFICO SUR") no cuenta como compañía.
    texto = re.sub(r"MAR\s+PAC[IÍ]FICO", "", texto, flags=re.IGNORECASE)
    conteos = {
        nombre: len(re.findall(patron, texto, re.IGNORECASE))
        for nombre, patron in _COMPANIAS
    }
    nombre, cantidad = max(conteos.items(), key=lambda item: item[1])
    if not cantidad:
        return None
    # Así figura en NetPolizas la factura de RIMAC S.A. ENTIDAD PRESTADORA DE SALUD.
    if nombre == "RIMAC" and re.search(r"ENTIDAD\s+PRESTADORA|\bEPS\b", texto, re.IGNORECASE):
        return "RIMAC EPS"
    return nombre


def extraer_liquidacion_comisiones(pdf_path: str | Path) -> LiquidacionComisiones:
    pdf_path = Path(pdf_path)
    tablas: list[TablaLiquidacion] = []
    contexto: dict = {}
    textos: list[str] = []

    with pdfplumber.open(str(pdf_path)) as pdf:
        for numero, page in enumerate(pdf.pages, start=1):
            textos.append((page.extract_text() or "").replace("(cid:9)", " "))
            try:
                tablas.extend(_extraer_tablas_pagina(page, numero, contexto))
            except Exception as error:  # una página rara no debe tumbar el resto
                logger.warning("No se pudo leer la tabla de la página {}: {}", numero, error)

    # Tablas que siguen en la página siguiente con los mismos encabezados se unen.
    unidas: list[TablaLiquidacion] = []
    for tabla in tablas:
        if unidas and unidas[-1].columnas == tabla.columnas:
            unidas[-1].filas.extend(tabla.filas)
        else:
            unidas.append(tabla)

    texto = "\n".join(textos)
    resultado = LiquidacionComisiones(
        archivo=pdf_path.name,
        compania=_detectar_compania(texto),
        factura=_buscar(r"\b(E\d{3}\s*-\s*\d+)\b", texto),
        numero_liquidacion=(
            _buscar(r"(?:liquidaci[oó]n|lote)[^\n]{0,25}?(?:nro\.?|n[uú]mero|n°)\s*[:.]?\s*([A-Z]{0,4}-?\d{4,})", texto)
            or _buscar(r"Liquidaci[oó]n\s+n[uú]mero\s*:?\s*([A-Z]{0,4}-?\d{4,})", texto)
            or _buscar(r"N[uú]mero\s+de\s+Lote\s*:?\s*(\d{4,})", texto)
            or _buscar(r"NroOp\s*:?\s*(\d{6,})", texto)
        ),
        fecha_emision=_buscar(r"Fecha\s+de\s+Emisi[oó]n\s*:?\s*(\d{2}/\d{2}/\d{4})", texto),
        moneda=_buscar(r"Tipo\s+de\s+Moneda\s*:?\s*([A-ZÁÉÍÓÚ ]+?)(?:\n|$)", texto),
        subtotal=_buscar(r"(?:Sub\s*Total\s*(?:Ventas)?|MONTO\s+IMPONIBLE|SALDO\s+NETO)\s*:?\s*(?:S/|\$|US\$)?\s*(-?[\d.,]+)", texto),
        igv=_buscar(r"\bIGV\s*:?\s*(?:S/|\$|US\$)?\s*(-?[\d.,]+)", texto),
        total=_buscar(r"(?:Importe\s+Total|NETO\s+A\s+PAGAR|SALDO\s+A\s+LIQUIDAR)\s*:?\s*(?:S/|\$|US\$)?\s*(-?[\d.,]+)", texto),
        tablas=unidas,
        texto=texto,
    )
    if not any(t.filas for t in unidas):
        try:
            resultado.texto_registros = _texto_registros_por_lectura(pdf_path)
        except Exception as error:
            logger.warning("No se pudo leer el PDF en orden de escritura: {}", error)
        if resultado.texto_registros:
            logger.info(
                "Liquidación {}: tabla no ubicada; {} registros leídos en orden de escritura.",
                pdf_path.name,
                len(resultado.texto_registros.splitlines()),
            )
    logger.info(
        "Liquidación leída: {} | compañía={} | tablas={} | filas={}",
        pdf_path.name,
        resultado.compania,
        len(unidas),
        sum(len(t.filas) for t in unidas),
    )
    return resultado
