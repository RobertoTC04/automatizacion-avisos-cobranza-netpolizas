import re
import unicodedata
from pathlib import Path

from app.core.currency import detectar_moneda_pdf
from app.core.logger import logger
from app.core.pdf_text_cache import extract_pdf_text
from app.extractors.pacifico_text_extractor import (
    inferir_ramo_producto_pacifico,
    normalizar_aviso_pacifico,
)
from app.models.pacifico import COMPANIA_PACIFICO_EPS, COMPANIA_PACIFICO_SEGUROS
from app.models.pacifico_pdf_data import PacificoPdfData


RUC_PACIFICO_SEGUROS = "20332970411"
RUC_PACIFICO_EPS = "20431115825"
RUC_PROPIOS_PACIFICO = {RUC_PACIFICO_SEGUROS, RUC_PACIFICO_EPS}
CLIENTES_INVALIDOS = {
    "CLIENTE SIN NOMBRE",
    "SIN NOMBRE",
    "NO IDENTIFICADO",
    "NO IDENTIFICADA",
}


def extraer_texto_pdf(pdf_path: str | Path) -> str:
    pdf = Path(pdf_path)
    if not pdf.exists():
        raise FileNotFoundError(f"No existe el PDF Pacífico: {pdf}")

    texto_completo = extract_pdf_text(pdf, mode="plain").strip()
    if not texto_completo:
        raise ValueError(f"No se pudo extraer texto del PDF Pacífico: {pdf}")

    return texto_completo


def extraer_texto_pdf_layout(pdf_path: str | Path) -> str:
    """Extrae texto preservando columnas cuando pypdf lo permite."""
    pdf = Path(pdf_path)
    return extract_pdf_text(pdf, mode="layout").strip()


def normalizar_texto(valor: str | None) -> str:
    if not valor:
        return ""
    valor = unicodedata.normalize("NFKD", str(valor))
    valor = "".join(c for c in valor if not unicodedata.combining(c))
    valor = re.sub(r"\s+", " ", valor)
    return valor.strip().upper()


def pdf_contiene_aviso_pacifico(pdf_path: str | Path, aviso_limpio: str) -> bool:
    texto = extraer_texto_pdf(pdf_path)
    return aviso_en_texto_pacifico(texto, aviso_limpio)


def aviso_en_texto_pacifico(texto: str, aviso_limpio: str) -> bool:
    """Valida el aviso exacto incluso si pypdf duplica columnas contiguas."""
    aviso = "".join(ch for ch in str(aviso_limpio or "") if ch.isdigit())
    if not aviso:
        return False
    repetido = rf"{re.escape(aviso)}(?:\s*{re.escape(aviso)})*"
    return re.search(rf"(?<!\d){repetido}(?!\d)", texto) is not None


def extraer_poliza_etiquetada_pacifico(
    texto: str,
    *,
    aviso_limpio: str | None = None,
    poliza_hint: str | None = None,
) -> str | None:
    """Extrae una póliza por contexto, sin depender de un diseño concreto.

    Recorre todas las etiquetas de póliza/contrato, reúne candidatos numéricos
    próximos, descarta el aviso y prioriza el valor preliminar cuando el PDF lo
    confirma. Tolera columnas duplicadas y etiquetas separadas del valor.
    """
    aviso = "".join(ch for ch in str(aviso_limpio or "") if ch.isdigit())
    hint = "".join(ch for ch in str(poliza_hint or "") if ch.isdigit())
    candidatos: list[tuple[int, int, str]] = []

    etiquetas = re.compile(
        r"P[oó]LIZA(?:\s*/\s*CONTRATO|\s*-?\s*CONTRATO)?(?:\s+N(?:RO\.?|[°º]))?"
        r"|N(?:RO\.?|[°º])\s*P[oó]LIZA|CONTRATO",
        re.IGNORECASE,
    )

    for etiqueta in etiquetas.finditer(texto):
        ventana = texto[etiqueta.end(): etiqueta.end() + 180]
        # Un número pegado a letras y guion ("R-7491825" en DOCUMENTO,
        # "C-5281947" en GIRO) es un documento, no la póliza.
        for numero in re.finditer(r"(?<![\d-])(\d{5,20})(?!\d)", ventana):
            valor = numero.group(1)
            if aviso and valor == aviso:
                continue
            distancia = numero.start()
            prioridad = 0
            if hint and valor == hint:
                prioridad += 100
            # La repetición inmediata suele indicar la misma celda duplicada.
            resto = ventana[numero.end():]
            if re.match(rf"\s*{re.escape(valor)}(?!\d)", resto):
                prioridad += 20
            # Evita números pertenecientes a una liquidación antes del valor.
            contexto_previo = normalizar_texto(ventana[:numero.start()])
            if "LIQUIDACION" in contexto_previo or "VIGENCIA" in contexto_previo:
                prioridad -= 15
            candidatos.append((prioridad, -distancia, valor))

    if not candidatos:
        return None
    candidatos.sort(reverse=True)
    return candidatos[0][2]


def valor_en_texto_pacifico(texto: str, valor: str | None) -> bool:

    if not valor:
        return True

    valor = str(valor).strip()
    if not valor:
        return True

    patron = re.escape(valor)
    return re.search(rf"(?<![A-Za-z0-9]){patron}(?![A-Za-z0-9])", texto, re.IGNORECASE) is not None


def _cliente_valido(cliente: str | None) -> bool:
    if not cliente:
        return False
    norm = normalizar_texto(cliente)
    if not norm or norm in CLIENTES_INVALIDOS:
        return False
    if "PACIFICO COMPANIA DE SEGUROS" in norm or "PACIFICO S.A. ENTIDAD PRESTADORA" in norm:
        return False
    return len(re.sub(r"[^A-Z0-9]", "", norm)) >= 4


def _documento_cliente_valido(documento: str | None) -> bool:
    if not documento:
        return False
    digitos = re.sub(r"\D", "", str(documento))
    return len(digitos) in {8, 9, 10, 11, 12} and digitos not in RUC_PROPIOS_PACIFICO


def _extraer_identidad_cliente_pacifico(texto: str, texto_layout: str) -> tuple[str | None, str | None]:
    """Extrae ASEGURADO/CONTRATANTE y su documento, vetando RUC propios de Pacífico."""
    combinado = f"{texto_layout}\n{texto}"

    # El cliente en NetPolizas es el CONTRATANTE: en Salud el ASEGURADO puede ser
    # otra persona (familiar), así que el contratante va primero.
    def limpiar(valor: str | None) -> str | None:
        if not valor:
            return None
        # Quita restos de etiqueta y el código interno de Pacífico:
        # ": : CLIENTE...", "(6080892) GLOBAL..." o "... DEMO 3244710".
        valor = re.sub(r"^[\s:#]+", "", valor)
        valor = re.sub(r"^(?:Asegurado|Contratante|Cliente)\s*[:#\s]+", "", valor, flags=re.IGNORECASE)
        valor = re.sub(r"^\(\d{5,}\)\s*", "", valor)
        # "CLIENTE DEMO SAC - 70000000713730": se quita el código interno (y el guion).
        valor = re.sub(r"(?:\s+-)?\s+\d{5,}$", "", valor).strip()
        # Algunas capas del PDF repiten el nombre pegado: "EMPRESA DEMO S.A.C.EMPRESA DEMO S.A.C."
        mitad = len(valor) // 2
        if len(valor) % 2 == 0 and valor[:mitad] == valor[mitad:]:
            valor = valor[:mitad]
        return valor or None

    def primer_cliente_valido(patrones: list[str], fuente: str) -> str | None:
        # Cada patrón por separado: si "Contratante" trae basura, se prueba el siguiente.
        for patron in patrones:
            valor = limpiar(buscar_valor([patron], fuente))
            if _cliente_valido(valor):
                return valor
        return None

    # Formato "Documento de liquidación": el nombre del contratante ocupa varias
    # líneas y termina en el código interno del cliente ("74989150").
    bloque = re.search(r"Contratante\s*\n(.+?)\n\s*\d{6,11}\s*\n\s*Asegurado", texto, re.IGNORECASE | re.DOTALL)
    if bloque:
        nombre = " ".join(
            re.sub(r"^[^A-Za-z0-9ÁÉÍÓÚÑ(]+", "", linea).strip() for linea in bloque.group(1).splitlines()
        )
        nombre = " ".join(nombre.split())
        if _cliente_valido(nombre):
            candidatos_doc = []
            for patron in (r"RUC\s*(?:N[º°O.]*)?\s*[:#]?\s*(\d{8,12})", r"DNI\s*[:#]?\s*(\d{8,12})"):
                candidatos_doc.extend(re.findall(patron, combinado, re.IGNORECASE))
            return nombre, next((d for d in candidatos_doc if _documento_cliente_valido(d)), None)

    cliente = primer_cliente_valido([
        # Con ":" obligatorio: las pólizas largas dicen "el CONTRATANTE tiene..." en sus cláusulas.
        r"CONTRATANTE\s*[:#]\s*\n?\s*([^\n:]{4,120}?)(?=\s{2,}|\n|RUC|DNI|ASEGURADO|ASESOR|MONEDA|PRIMA|$)",
        r"(?<![A-Za-z])Cliente\s*:\s*([^\n:]{4,120}?)(?=\s{2,}|\s+\d{5,}|\n|$)",
        r"ASEGURADO\s*[:#]?\s*\n?\s*([^\n:]{4,120}?)(?=\s{2,}|\n|RUC|DNI|ASESOR|MONEDA|PRIMA|$)",
        r"Nombre\s+o\s+Raz[oó]n\s+Social\s*[:#]?\s*(.+?)(?:\n|$)",
    ], texto_layout) or primer_cliente_valido([
        # Respaldo con el texto lineal.
        r"Contratante\s*[:#]\s*(.+?)(?:\n|\r|$)",
        r"(?<![A-Za-z])Cliente\s*:\s*(.+?)(?:\s+\d{5,})?(?:\n|\r|$)",
        r"Asegurado\s*[:#]?\s*(.+?)(?:\n|\r|$)",
    ], texto)

    # Recopila candidatos y excluye siempre los RUC propios de Pacífico.
    candidatos = []
    for patron in (
        r"RUC\s*(?:N[º°O.]*)?\s*[:#]?\s*(\d{8,12})",
        r"DNI\s*/\s*RUC\s*[:#]?\s*(\d{8,12})",
        # Aviso de cobranza: "R.U.C. N°        : 40270986266".
        r"R\.U\.C\.\s*N[º°O.]*\s*[:#]\s*(\d{8,12})",
        r"DOC(?:UMENTO)?\.?\s*(?:DE\s+)?IDENTIDAD\s*[:#]?\s*(\d{8,12})",
        r"DNI\s*[:#]?\s*(\d{8,12})",
    ):
        candidatos.extend(re.findall(patron, combinado, re.IGNORECASE))

    documento = next((d for d in candidatos if _documento_cliente_valido(d)), None)
    return cliente, documento


def validar_pdf_pacifico_para_trama(
    texto: str,
    pdf_data: PacificoPdfData,
    aviso_limpio_hint: str | None = None,
    poliza_hint: str | None = None,
) -> tuple[bool, list[str]]:

    faltantes: list[str] = []
    normalizado = normalizar_texto(texto)

    if aviso_limpio_hint and not aviso_en_texto_pacifico(texto, aviso_limpio_hint):
        faltantes.append("aviso_no_encontrado_en_pdf")

    if not pdf_data.poliza_certf:
        faltantes.append("poliza_no_extraida_del_pdf")

    if not pdf_data.fecha_emision:
        faltantes.append("fecha_emision")

    if not pdf_data.vigencia_inicio:
        faltantes.append("vigencia_inicio")

    if not pdf_data.vigencia_fin:
        faltantes.append("vigencia_fin")

    if not re.fullmatch(r"\d{5,20}", str(pdf_data.poliza_certf or "")):
        faltantes.append("poliza_invalida_no_numerica")

    if not _cliente_valido(pdf_data.cliente):
        faltantes.append("cliente_no_confirmado_en_pdf")

    if not _documento_cliente_valido(pdf_data.ruc):
        faltantes.append("documento_cliente_no_confirmado_en_pdf")

    if "VIGENCIA" not in normalizado:
        faltantes.append("texto_sin_vigencia")

    tiene_prima_comercial = (
        pdf_data.prima_neta is not None
        or any(
            etiqueta in normalizado
            for etiqueta in (
                "PRIMA COMERCIAL",
                "PRIMA AFECTA",
                "PRIMA NETA",
                "IMPORTE PRIMA",
                "OP. GRAVADAS",
                "OP GRAVADAS",
                "PRIMA:",
            )
        )
    )
    if not tiene_prima_comercial:
        faltantes.append("prima_no_extraida")

    tiene_total_cobrar = (
        pdf_data.prima_total is not None
        or any(
            etiqueta in normalizado
            for etiqueta in (
                "TOTAL A COBRAR",
                "TOTAL A PAGAR",
                "PRIMA COMERCIAL TOTAL",
                "PRIMA TOTAL",
                "IMPORTE TOTAL",
                "TOTAL COBRAR",
                "TOTAL PAGAR",
            )
        )
    )
    if not tiene_total_cobrar:
        faltantes.append("total_no_extraido")

    return not faltantes, faltantes


def detectar_moneda_pacifico(texto: str) -> str | None:
    """Detecta moneda Pacífico priorizando el campo MONEDA del documento."""
    moneda = detectar_moneda_pdf(texto)
    if moneda:
        return moneda

    normalizado = normalizar_texto(texto)
    explicita = re.search(
        r"\bMONEDA\b\s*[:#-]?\s*(DOLAR(?:ES)?(?:\s+AMERICANO(?:S)?)?|USD|US\$|SOLES?|PEN|S/\.?)",
        normalizado,
        re.IGNORECASE,
    )
    if explicita:
        token = explicita.group(1).upper()
        return "US$" if ("DOLAR" in token or "USD" in token or "US$" in token) else "S/."

    return None


def detectar_compania_desde_pdf(texto: str) -> str | None:
    normalizado = normalizar_texto(texto)
    if "20431115825" in normalizado or "ENTIDAD PRESTADORA DE SALUD" in normalizado or "PACIFICO EPS" in normalizado:
        return COMPANIA_PACIFICO_EPS
    if "20332970411" in normalizado or "COMPANIA DE SEGUROS Y REASEGUROS" in normalizado:
        return COMPANIA_PACIFICO_SEGUROS
    return None


def buscar_fecha(patterns: list[str], texto: str) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, texto, re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(1).strip()
    return None




def _normalizar_fecha(fecha: str) -> str:
    return fecha.strip()


_MESES = {
    "ENERO": "01", "FEBRERO": "02", "MARZO": "03", "ABRIL": "04", "MAYO": "05", "JUNIO": "06",
    "JULIO": "07", "AGOSTO": "08", "SEPTIEMBRE": "09", "SETIEMBRE": "09", "OCTUBRE": "10",
    "NOVIEMBRE": "11", "DICIEMBRE": "12",
}


def _extraer_fecha_emision_pacifico(texto: str) -> str | None:
    """Extrae la fecha de emisión tolerando columnas/capas duplicadas.

    Algunos PDF intercalan etiquetas de dos copias visuales y dejan una fecha
    de vencimiento inmediatamente después de la primera etiqueta de emisión.
    Se reúnen candidatos cercanos a todas las etiquetas y se prioriza el valor
    repetido y más próximo, en vez de aceptar ciegamente la primera coincidencia.
    """
    etiqueta = re.compile(r"Fecha\s+(?:de\s+)?Emisi[oó]n\s*[:#]?", re.IGNORECASE)
    candidatos: list[tuple[str, int]] = []
    for match in etiqueta.finditer(texto):
        ventana = texto[match.end(): match.end() + 90]
        for fecha in re.finditer(r"(\d{2}/\d{2}/\d{4})", ventana):
            candidatos.append((_normalizar_fecha(fecha.group(1)), fecha.start()))

    if not candidatos:
        # Aviso de cobranza de Salud: "Emitido el 04 de Noviembre del 2026".
        emitido = re.search(
            r"Emitido\s+el\s+(\d{1,2})\s+de\s+([A-Za-zÁÉÍÓÚáéíóú]+)\s+del?\s+(\d{4})",
            texto,
            re.IGNORECASE,
        )
        if emitido:
            mes = _MESES.get(normalizar_texto(emitido.group(2)))
            if mes:
                return f"{int(emitido.group(1)):02d}/{mes}/{emitido.group(3)}"
        return buscar_fecha(
            [
                r"Emisi[oó]n\s*[:#]?\s*(\d{2}/\d{2}/\d{4})",
                r"FECHA\s*[:#]?\s*(\d{2}/\d{2}/\d{4})",
            ],
            texto,
        )

    frecuencias: dict[str, int] = {}
    distancia_minima: dict[str, int] = {}
    for valor, distancia in candidatos:
        frecuencias[valor] = frecuencias.get(valor, 0) + 1
        distancia_minima[valor] = min(distancia_minima.get(valor, distancia), distancia)

    return max(
        frecuencias,
        key=lambda valor: (frecuencias[valor], -distancia_minima[valor]),
    )


def _extraer_vigencia_pacifico(texto: str) -> tuple[str | None, str | None]:
    """Extrae vigencia aun cuando pypdf invierte o duplica columnas.

    Prioriza pares explícitos fecha-al/hasta-fecha. Como respaldo, acepta el
    formato desordenado generado por ciertas capas PDF: `Vigencia: al FECHA FECHA`.
    No usa pólizas, avisos ni nombres concretos.
    """
    candidatos: list[tuple[int, str, str]] = []
    marcadores = list(re.finditer(r"Vigencia", texto, re.IGNORECASE))

    for marcador in marcadores:
        inicio = max(0, marcador.start() - 90)
        fin = min(len(texto), marcador.end() + 180)
        ventana = texto[inicio:fin]
        relativo = marcador.start() - inicio

        # Formato normal: FECHA al/hasta FECHA, cerca de la etiqueta Vigencia.
        for match in re.finditer(
            r"(\d{2}/\d{2}/\d{4})\s*(?:hasta|al|-)\s*(\d{2}/\d{2}/\d{4})",
            ventana,
            re.IGNORECASE,
        ):
            desde, hasta = match.group(1), match.group(2)
            try:
                from datetime import datetime
                if datetime.strptime(desde, "%d/%m/%Y") > datetime.strptime(hasta, "%d/%m/%Y"):
                    continue
            except ValueError:
                continue
            distancia = min(abs(match.start() - relativo), abs(match.end() - relativo))
            candidatos.append((100 - distancia, desde, hasta))

        # Formato intercalado: `Vigencia : al01/06/2026 30/06/2026`.
        despues = ventana[relativo:]
        raro = re.search(
            r"Vigencia\s*(?:Desde)?\s*[:#]?\s*(?:hasta|al|-)\s*"
            r"(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})",
            despues,
            re.IGNORECASE,
        )
        if raro:
            desde, hasta = raro.group(1), raro.group(2)
            try:
                from datetime import datetime
                if datetime.strptime(desde, "%d/%m/%Y") <= datetime.strptime(hasta, "%d/%m/%Y"):
                    candidatos.append((90, desde, hasta))
            except ValueError:
                pass

    if not candidatos:
        # Factura electrónica (F050...): la fila de la tabla trae
        # "DOCUMENTO POLIZA GIRO 01/09/2026 30/09/2026", solo separadas por espacio.
        for match in re.finditer(
            r"\b\d{5,}\s+\d{5,}\s+\d{1,4}\s+(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})",
            texto,
        ):
            desde, hasta = match.group(1), match.group(2)
            try:
                from datetime import datetime
                if datetime.strptime(desde, "%d/%m/%Y") <= datetime.strptime(hasta, "%d/%m/%Y"):
                    candidatos.append((80, desde, hasta))
            except ValueError:
                continue

    if not candidatos:
        return None, None

    # Repeticiones de la misma pareja aumentan la confianza.
    frecuencia: dict[tuple[str, str], int] = {}
    mejor_score: dict[tuple[str, str], int] = {}
    for score, desde, hasta in candidatos:
        clave = (desde, hasta)
        frecuencia[clave] = frecuencia.get(clave, 0) + 1
        mejor_score[clave] = max(mejor_score.get(clave, score), score)

    desde, hasta = max(
        frecuencia,
        key=lambda clave: (frecuencia[clave], mejor_score[clave]),
    )
    return desde, hasta

def buscar_valor(patterns: list[str], texto: str) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, texto, re.IGNORECASE | re.DOTALL)
        if match:
            return " ".join(match.group(1).split())
    return None


def convertir_float(valor: str | None) -> float | None:
    if not valor:
        return None
    try:
        valor = valor.replace("S/", "").replace(" ", "")
        if "," in valor and "." in valor:
            if valor.rfind(",") > valor.rfind("."):
                valor = valor.replace(".", "").replace(",", ".")
            else:
                valor = valor.replace(",", "")
        else:
            valor = valor.replace(",", ".")
        return float(valor)
    except ValueError:
        return None


def extraer_concepto_pacifico(texto: str) -> str | None:

    lineas = [" ".join(linea.split()) for linea in texto.splitlines() if linea.strip()]

    ruido = (
        "BANCO",
        "PAGAR",
        "SELECCIONAR",
        "TELECREDITO",
        "VENTANILLA",
        "AGENTE",
        "CUENTA",
    )

    claves_fuertes = (
        "SCTR",
        "MULTISALUD",
        "RED PREFERENTE",
        "SALUD ESENCIAL",
        "ASISTENCIA MEDICA",
        "ACCIDENTES DE TRABAJO",
        "PENSIONES",
        "AM05",
        "MSLD",
        "AM17",
        "VIDA LEY",
        "D.L.688",
        "DL 688",
        "EMPLEADOS",
        "SEGURO DE HOGAR",
        "HOGAR",
    )

    for linea in lineas:
        normalizada = normalizar_texto(linea)
        if "POLIZA" in normalizada and ("VIDA LEY" in normalizada or "D.L.688" in normalizada or "DL 688" in normalizada):
            return linea

    for linea in lineas:
        normalizada = normalizar_texto(linea)
        if any(palabra in normalizada for palabra in ruido):
            continue
        if any(clave in normalizada for clave in claves_fuertes):
            return linea

    return buscar_valor(
        [
            r"Concepto\s*[:#]?\s*(.+?)(?:\n|$)",
            r"Producto\s*[:#]?\s*(.+?)(?:\n|$)",
            r"Ramo\s*[:#]?\s*(.+?)(?:\n|$)",
        ],
        texto,
    )


def _aviso_por_columna_acob(texto_layout: str) -> str | None:
    """Factura Pacífico EPS: el aviso está en la columna A/COB de la tabla.

        PRODUCTO     A/COB      DOCUMENTO    POLIZA   ...
        SCTR         70471109   R-1895302    7743455  ...
    """
    lineas = texto_layout.splitlines()
    for indice, linea in enumerate(lineas):
        columna = re.search(r"A\s*/\s*COB", linea, re.IGNORECASE)
        if not columna or not re.search(r"P[OÓ]LIZA", linea, re.IGNORECASE):
            continue
        for fila in lineas[indice + 1 : indice + 6]:
            for numero in re.finditer(r"\d{6,12}", fila):
                if abs(numero.start() - columna.start()) <= 12:
                    return numero.group(0)
    return None


def _aviso_por_columna_documento(texto_layout: str) -> str | None:
    """Factura Pacífico Seguros: el aviso está en la columna DOCUMENTO de la tabla.

        PRODUCTO / RAMO               DOCUMENTO       POLIZA       GIRO   ...
        SEGURO DE ACCIDENTES GRUPAL   AC 486855202    4074692065   ...
        62 - Acc. de Trabajo          1658070         240707888    ...
    """
    lineas = texto_layout.splitlines()
    for indice, linea in enumerate(lineas):
        columna = re.search(r"\bDOCUMENTO\b", linea, re.IGNORECASE)
        if not columna or not re.search(r"P[OÓ]LIZA", linea, re.IGNORECASE) or not re.search(r"\bGIRO\b", linea, re.IGNORECASE):
            continue
        for fila in lineas[indice + 1 : indice + 4]:
            for numero in re.finditer(r"(?<![\d/])\d{5,12}(?![\d/])", fila):
                if abs(numero.start() - columna.start()) <= 15:
                    return numero.group(0)
    return None


def _moneda_total_aviso_cobranza(texto: str) -> str | None:
    """Aviso de cobranza: el total va con su moneda ("S/.  2,364.75" o "US$  1,944.64")."""
    if not re.search(r"AVISO\s+DE\s+COBRANZA", texto, re.IGNORECASE):
        return None
    total = re.search(r"^\s*(US\$|S/\.?)\s+\d[\d,]*\.\d{2}\s*$", texto, re.MULTILINE)
    if not total:
        # Vehicular: "ADIC. + IGV (Dólares Americanos)" / "(Soles)".
        nombre = re.search(r"\((D[oó]lares\s+Americanos|Soles)\)", texto, re.IGNORECASE)
        if nombre:
            return "S/." if nombre.group(1).upper() == "SOLES" else "US$"
        return None
    return "US$" if total.group(1) == "US$" else "S/."


def _recortar_aviso_cobranza(texto: str) -> str:
    """Si el PDF trae la hoja "AVISO DE COBRANZA N° ...", devuelve solo esa hoja.

    Las pólizas completas de Pacífico (Salud, Transportes, etc.) traen carta,
    resumen, aviso de cobranza, convenio y condiciones. El aviso termina en la
    marca "AVISCOBP". Si no hay esa hoja, el texto se devuelve igual.
    """
    inicio = re.search(r"(?:RUC\s+Nro\.?\s*\d{11}\s*)?AVISO\s+DE\s+COBRANZA\s+N\S{0,3}\s*\d{5,12}", texto, re.IGNORECASE)
    if not inicio:
        return texto
    fin = re.search(r"AVISCOBP", texto[inicio.start():], re.IGNORECASE)
    final = inicio.start() + (fin.end() if fin else 3000)
    return texto[inicio.start():final]


def extraer_datos_pdf_pacifico(
    pdf_path: str | Path,
    aviso_limpio_hint: str | None = None,
    poliza_hint: str | None = None,
    compania_hint: str | None = None,
    prod_hint: str | None = None,
    ram_hint: str | None = None,
    concepto_hint: str | None = None,
) -> PacificoPdfData:

    texto = extraer_texto_pdf(pdf_path)
    texto_layout = extraer_texto_pdf_layout(pdf_path)
    # Póliza completa (carta + aviso de cobranza + convenio + condiciones): solo
    # se lee la hoja del aviso; el resto del texto confunde el ramo y los montos.
    texto, texto_layout = _recortar_aviso_cobranza(texto), _recortar_aviso_cobranza(texto_layout)
    texto_busqueda = f"{texto_layout}\n{texto}"

    aviso_raw = None
    if aviso_limpio_hint and aviso_en_texto_pacifico(texto_busqueda, aviso_limpio_hint):
        aviso_raw = aviso_limpio_hint
    else:
        aviso_raw = buscar_valor(
            [
                r"AVISO\s+DE\s+COBRANZA\s+N\S{0,3}\s*(\d{5,12})",
                r"A\s*/\s*COB\s*[:#]?[^\n\r]*[\n\r\s]+(\d{3,12})",
                r"A\s*/\s*COB\s*[:#]?\s*(\d{3,12})",
                r"Aviso(?:\s+de)?\s+Cobranza\s*[:#]?\s*(\d{3,12})",
                r"Av\.?\s*Cob\.?\s*[:#]?\s*(\d{3,12})",
                r"AvCob\s*[:#]?\s*(\d{3,12})",
                r"\bAVISO\s*[:#]?\s*(\d{3,12})",
                # Formato "Documento de liquidación" (ej. SCTR Pensión):
                # "LIQUIDACION DE PRIMA N° 1667138" es el aviso.
                r"LIQUIDACI.N\s+DE\s+PRIMA\s+N\S{0,3}\s*(\d{5,12})",
            ],
            texto_busqueda,
        ) or _aviso_por_columna_acob(texto_layout) or _aviso_por_columna_documento(texto_layout)

    if not aviso_raw:
        raise ValueError("No se pudo extraer aviso del PDF Pacífico.")

    aviso_original, aviso_limpio = normalizar_aviso_pacifico(aviso_raw)

    poliza_extraida = extraer_poliza_etiquetada_pacifico(
        texto_busqueda,
        aviso_limpio=aviso_limpio,
        poliza_hint=poliza_hint,
    )
    # Si el número de póliza de entrada está presente en el PDF, se conserva.
    # Si no, se permite usar la póliza oficial extraída del documento.
    hint_numerico = re.sub(r"\D", "", str(poliza_hint or ""))
    if hint_numerico and valor_en_texto_pacifico(texto_busqueda, hint_numerico):
        poliza_certf = hint_numerico
    else:
        poliza_certf = poliza_extraida or hint_numerico or None

    # Invariante Pacífico: una póliza nunca puede convertirse en una palabra de cabecera
    # como GIRO/PRODUCTO. Solo se aceptan identificadores numéricos.
    if not poliza_certf or not re.fullmatch(r"\d{5,20}", str(poliza_certf)):
        raise ValueError(
            f"No se pudo extraer una póliza numérica válida del PDF Pacífico: {poliza_certf!r}"
        )

    # En algunas facturas la fecha queda lejos de su etiqueta en el texto plano;
    # el texto por posiciones ("FECHA DE EMISIÓN : 03/11/2026") la conserva junta.
    fecha_emision = _extraer_fecha_emision_pacifico(texto) or _extraer_fecha_emision_pacifico(texto_layout)
    vigencia_inicio, vigencia_fin = _extraer_vigencia_pacifico(texto)

    compania = compania_hint or detectar_compania_desde_pdf(texto_busqueda)

    concepto = extraer_concepto_pacifico(texto_layout) or extraer_concepto_pacifico(texto) or concepto_hint

    ramo, producto = inferir_ramo_producto_pacifico(
        compania=compania or compania_hint or "",
        prod=prod_hint,
        ram=ram_hint,
        concepto=concepto,
        texto_pdf=texto_busqueda,
    )

    cliente, ruc = _extraer_identidad_cliente_pacifico(texto, texto_layout)

    prima_total = convertir_float(
        buscar_valor(
            [
                # Aviso de cobranza de Salud: "I.G.V. 360.72  S/. 2,364.75".
                r"I\.G\.V\.\s+[\d.,]+\s+(?:S/\.?|US\$|\$)\s*([\d.,]+)",
                r"Importe\s+Total\s*[:#]?\s*(?:S/\.?|US\$|\$)?\s*([\d.,]+)",
                r"Prima\s+Total\s*[:#]?\s*([\d.,]+)",
                r"Total\s+(?:a\s+Cobrar|a\s+Pagar)\s*[:#]?\s*(?:S/\.?|US\$|\$)?\s*(\d[\d,]*\.\d{2})",
                r"TOTAL\s*[:#]?\s*([\d.,]+)",
            ],
            texto,
        )
    )
    if prima_total is None:
        # En facturas F050 el texto plano sale desordenado; el de columnas conserva
        # "IMPORTE TOTAL   S/   143.46" en una sola línea.
        prima_total = convertir_float(
            buscar_valor([r"Importe\s+Total\s*[:#]?\s*(?:S/\.?|US\$|\$)?\s*([\d.,]+)"], texto_layout)
        )
    prima_neta = convertir_float(
        buscar_valor(
            [
                r"Prima\s+Neta\s*[:#]?\s*([\d.,]+)",
                r"Prima\s+Afecta\s*[:#]?\s*([\d.,]+)",
                # "PRIMA COMERCIAL : 266.84" (el IGV va aparte en este formato).
                r"Prima\s+Comercial\s*[:#]?\s*(\d[\d,]*\.\d{2})",
                r"Op\.?\s*Gravad(?:a|as)\s*[$S/]*\s*[:#]?\s*([\d.,]+)",
                r"Prima\s*[:#]?\s*([\d.,]+)",
                r"Importe\s*[:#]?\s*([\d.,]+)",
            ],
            texto,
        )
    )

    datos = PacificoPdfData(
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        poliza_certf=poliza_certf,
        fecha_emision=fecha_emision,
        vigencia_inicio=vigencia_inicio,
        vigencia_fin=vigencia_fin,
        compania=compania,
        ramo=ramo,
        producto=producto,
        concepto=concepto,
        cliente=cliente,
        ruc=ruc,
        moneda=detectar_moneda_pacifico(texto_busqueda) or _moneda_total_aviso_cobranza(texto_layout),
        prima_neta=prima_neta,
        prima_total=prima_total,
    )

    if not _cliente_valido(datos.cliente):
        raise ValueError("PDF Pacífico sin cliente/asegurado confirmado. No es seguro continuar a NetPolizas.")
    if not _documento_cliente_valido(datos.ruc):
        # Personas naturales (Salud) suelen venir sin RUC/DNI en el aviso: el cliente
        # se busca por nombre en el NET (solo se acepta si hay un único resultado).
        logger.warning(
            "PDF Pacífico sin RUC/DNI del cliente; se buscará por nombre: {}",
            datos.cliente,
        )

    logger.success(f"Datos PDF Pacífico extraídos: {datos}")
    return datos


def nombre_pdf_pacifico(poliza_certf: str, aviso_limpio: str) -> str:
    return f"{poliza_certf}_{aviso_limpio}.pdf"
