import re
import unicodedata
from pathlib import Path

from app.core.currency import detectar_moneda_pdf
from app.core.logger import logger
from app.core.pdf_text_cache import extract_pdf_text
from app.extractors.rimac_text_extractor import (
    inferir_ramo_producto_rimac,
    normalizar_aviso_rimac,
    normalizar_poliza_rimac,
)
from app.models.rimac import COMPANIA_RIMAC_SEGUROS
from app.models.rimac_pdf_data import RimacPdfData


def extraer_texto_pdf(pdf_path: str | Path) -> str:
    pdf = Path(pdf_path)
    if not pdf.exists():
        raise FileNotFoundError(f"No existe el PDF Rímac: {pdf}")

    texto_completo = extract_pdf_text(pdf, mode="plain").strip()
    if not texto_completo:
        raise ValueError(f"No se pudo extraer texto del PDF Rímac: {pdf}")

    return texto_completo




def normalizar_texto(valor: str | None) -> str:
    if not valor:
        return ""
    valor = unicodedata.normalize("NFKD", str(valor))
    valor = "".join(c for c in valor if not unicodedata.combining(c))
    valor = re.sub(r"\s+", " ", valor)
    return valor.strip().upper()


def convertir_float(valor: str | None) -> float | None:
    if not valor:
        return None
    try:
        valor = valor.replace("S/", "").replace(" ", "").replace("%", "")
        negativo = valor.startswith("-")
        valor = valor.lstrip("-")
        if "," in valor and "." in valor:
            if valor.rfind(",") > valor.rfind("."):
                valor = valor.replace(".", "").replace(",", ".")
            else:
                valor = valor.replace(",", "")
        else:
            valor = valor.replace(",", ".")
        numero = float(valor)
        return -numero if negativo else numero
    except ValueError:
        return None


def aviso_en_texto_rimac(texto: str, aviso_limpio: str, aviso_original: str | None = None) -> bool:
    aviso = re.escape(str(aviso_limpio).strip())
    if re.search(rf"(?<!\d){aviso}(?!\d)", texto):
        return True

    if aviso_original:
        original = re.escape(aviso_original)
        if re.search(original, texto, re.IGNORECASE):
            return True

    # Soporta LQ 178... / LQ-178... / CC 117...
    return re.search(rf"(?:LQ|CC)\s*-?\s*{aviso}(?!\d)", texto, re.IGNORECASE) is not None


def pdf_contiene_aviso_rimac(pdf_path: str | Path, aviso_limpio: str, aviso_original: str | None = None) -> bool:
    texto = extraer_texto_pdf(pdf_path)
    return aviso_en_texto_rimac(texto, aviso_limpio, aviso_original=aviso_original)


RUC_RIMAC = "20100041953"


def buscar_valor(patterns: list[str], texto: str) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, texto, re.IGNORECASE | re.DOTALL)
        if match:
            return " ".join(match.group(1).split())
    return None


FECHA_RIMAC_RE = r"\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{4}"
FECHA_RIMAC_LITERAL_RE = (
    r"\d{1,2}\s+de\s+"
    r"[A-Za-zÁÉÍÓÚáéíóúÑñ]+"
    r"\s+de(?:l)?\s+\d{4}"
)

MESES_RIMAC = {
    "ENERO": 1,
    "FEBRERO": 2,
    "MARZO": 3,
    "ABRIL": 4,
    "MAYO": 5,
    "JUNIO": 6,
    "JULIO": 7,
    "AGOSTO": 8,
    "SETIEMBRE": 9,
    "SEPTIEMBRE": 9,
    "OCTUBRE": 10,
    "NOVIEMBRE": 11,
    "DICIEMBRE": 12,
}


def normalizar_fecha_rimac(valor: str | None) -> str | None:

    if not valor:
        return None

    valor = " ".join(str(valor).split())

    match = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", valor)
    if match:
        dia = int(match.group(1))
        mes = int(match.group(2))
        anio = int(match.group(3))
        return f"{dia:02d}/{mes:02d}/{anio:04d}"

    match = re.search(
        r"(\d{1,2})\s+de\s+([A-Za-zÁÉÍÓÚáéíóúÑñ]+)\s+de(?:l)?\s+(\d{4})",
        valor,
        re.IGNORECASE,
    )
    if match:
        dia = int(match.group(1))
        mes_nombre = normalizar_texto(match.group(2))
        mes = MESES_RIMAC.get(mes_nombre)
        if not mes:
            return None
        anio = int(match.group(3))
        return f"{dia:02d}/{mes:02d}/{anio:04d}"

    return None

def buscar_fecha(patterns: list[str], texto: str) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, texto, re.IGNORECASE | re.DOTALL)
        if match:
            return normalizar_fecha_rimac(match.group(1).strip())
    return None


def _fechas_en_bloque(bloque: str) -> list[str]:
    return [normalizar_fecha_rimac(match.group(0)) for match in re.finditer(FECHA_RIMAC_RE, bloque)]


def _extraer_vigencia_desde_hasta_desordenado(texto: str) -> tuple[str | None, str | None]:

    texto_plano = re.sub(r"\s+", " ", texto)

    for etiqueta in (
        r"Vigencia\s+de\s+P[oó]liza",
        r"Vigencia\s+de\s+Endoso",
        r"Vigencia",
        r"Periodo\s+de\s+Vigencia",
        r"Per[ií]odo\s+de\s+Vigencia",
    ):
        for match in re.finditer(etiqueta, texto_plano, re.IGNORECASE):
            bloque = texto_plano[match.start(): match.start() + 2000]
            desde = re.search(r"\bDesde\b", bloque, re.IGNORECASE)
            hasta = re.search(r"\bHasta\b|\bal\b", bloque, re.IGNORECASE)
            if not desde or not hasta or hasta.start() <= desde.start():
                continue

            bloque_inicio = bloque[desde.end():hasta.start()]
            bloque_fin = bloque[hasta.end():]

            fechas_inicio = _fechas_en_bloque(bloque_inicio)
            fechas_fin = _fechas_en_bloque(bloque_fin)

            if fechas_inicio and fechas_fin:
                return fechas_inicio[0], fechas_fin[0]

    return None, None



def _extraer_vigencia_desde_hasta_flexible(texto: str) -> tuple[str | None, str | None]:

    texto_plano = re.sub(r"\s+", " ", texto)

    etiquetas = [
        r"Vigencia\s+de\s+P[oó]liza",
        r"Vigencia\s+de\s+Endoso",
        r"Vigencia",
        r"Periodo\s+de\s+Vigencia",
        r"Per[ií]odo\s+de\s+Vigencia",
    ]

    for etiqueta in etiquetas:
        for match in re.finditer(etiqueta, texto_plano, re.IGNORECASE):
            bloque = texto_plano[match.start(): match.start() + 2000]

            # Caso flexible: entre Desde y Hasta puede existir texto desordenado,
            # otra etiqueta, direcciones, duplicados, etc.
            m = re.search(
                rf"Desde\b.*?({FECHA_RIMAC_RE}).*?Hasta\b.*?({FECHA_RIMAC_RE})",
                bloque,
                re.IGNORECASE | re.DOTALL,
            )
            if m:
                return normalizar_fecha_rimac(m.group(1)), normalizar_fecha_rimac(m.group(2))

            # Variante sin palabras Desde/Hasta claras, pero con 'al'.
            m = re.search(
                rf"({FECHA_RIMAC_RE})\s*(?:al|AL|a|-|–|—)\s*({FECHA_RIMAC_RE})",
                bloque,
                re.IGNORECASE | re.DOTALL,
            )
            if m:
                return normalizar_fecha_rimac(m.group(1)), normalizar_fecha_rimac(m.group(2))

    return None, None



def _extraer_vigencia_tabla_vertical_rimac(texto: str) -> tuple[str | None, str | None]:
    lineas = [linea.strip() for linea in texto.splitlines() if linea.strip()]
    if not lineas:
        return None, None

    indice_vigencia: int | None = None
    for idx, linea in enumerate(lineas):
        linea_norm = normalizar_texto(linea)
        if "VIGENCIA" in linea_norm:
            indice_vigencia = idx
            break

    if indice_vigencia is None:
        return None, None

    limite = min(len(lineas), indice_vigencia + 80)
    for linea in lineas[indice_vigencia + 1:limite]:
        fechas = [fecha for fecha in _fechas_en_bloque(linea) if fecha]
        if len(fechas) >= 2:
            inicio, fin = fechas[0], fechas[1]
            if inicio and fin and inicio != fin:
                return inicio, fin

    for pos in range(indice_vigencia + 1, limite - 1):
        fechas_1 = [fecha for fecha in _fechas_en_bloque(lineas[pos]) if fecha]
        fechas_2 = [fecha for fecha in _fechas_en_bloque(lineas[pos + 1]) if fecha]
        if len(fechas_1) == 1 and len(fechas_2) == 1 and fechas_1[0] != fechas_2[0]:
            return fechas_1[0], fechas_2[0]

    return None, None

def extraer_vigencia_rimac(texto: str) -> tuple[str | None, str | None]:
    inicio_desordenado, fin_desordenado = _extraer_vigencia_desde_hasta_desordenado(texto)
    if inicio_desordenado and fin_desordenado:
        return inicio_desordenado, fin_desordenado

    inicio_flexible, fin_flexible = _extraer_vigencia_desde_hasta_flexible(texto)
    if inicio_flexible and fin_flexible:
        return inicio_flexible, fin_flexible

    inicio_tabla, fin_tabla = _extraer_vigencia_tabla_vertical_rimac(texto)
    if inicio_tabla and fin_tabla:
        return inicio_tabla, fin_tabla

    separador = r"(?:hasta|Hasta|HASTA|al|AL|a|-|–|—)"
    patrones = [
        rf"Vigencia\s+de\s+P[oó]liza\s*[:#*]?\s*Desde\s*({FECHA_RIMAC_RE})\s*{separador}\s*({FECHA_RIMAC_RE})",
        rf"Vigencia\s+de\s+Endoso\s*[:#*]?\s*Desde\s*({FECHA_RIMAC_RE})\s*{separador}\s*({FECHA_RIMAC_RE})",
        rf"Vigencia[^\n]{{0,120}}?Desde\s*({FECHA_RIMAC_RE})\s*{separador}\s*({FECHA_RIMAC_RE})",
        rf"Vigencia\s*[:#*]?\s*(?:\n|\r|\s)*({FECHA_RIMAC_RE})\s*{separador}\s*({FECHA_RIMAC_RE})",
        rf"Vigencia[^\d]{{0,180}}?({FECHA_RIMAC_RE})\s*{separador}\s*({FECHA_RIMAC_RE})",
        rf"(?:Periodo|Per[ií]odo)\s+(?:de\s+)?Vigencia[^\d]{{0,180}}?({FECHA_RIMAC_RE})\s*{separador}\s*({FECHA_RIMAC_RE})",
        rf"(?:del|desde)\s*({FECHA_RIMAC_RE})\s*{separador}\s*({FECHA_RIMAC_RE})(?=[^\n]{{0,80}}Vigencia|[^\n]{{0,80}}vigencia|[^\n]{{0,80}}cobertura)",
    ]

    for patron in patrones:
        match = re.search(patron, texto, re.IGNORECASE | re.DOTALL)
        if match:
            return normalizar_fecha_rimac(match.group(1)), normalizar_fecha_rimac(match.group(2))

    for palabra in ("Vigencia", "VIGENCIA", "vigencia", "Periodo", "PERIODO", "Período", "PERÍODO"):
        for match in re.finditer(palabra, texto):
            bloque = texto[match.start(): match.start() + 350]
            fechas = [fecha for fecha in _fechas_en_bloque(bloque) if fecha]
            if len(fechas) >= 2:
                inicio = fechas[0]
                fin = next((fecha for fecha in fechas[1:] if fecha != inicio), fechas[1])
                return inicio, fin

    return None, None


def extraer_ramo_pdf(texto: str) -> str | None:
    return buscar_valor(
        [
            r"Ramo\s*[:#]?\s*(.+?)(?:\n|$)",
            r"Producto\s*[:#]?\s*(.+?)(?:\n|$)",
        ],
        texto,
    )


def extraer_cobertura_pdf(texto: str) -> str | None:
    return buscar_valor(
        [
            r"Cobertura\s*[:#]?\s*(.+?)(?:\n|$)",
            r"Coberturas\s*[:#]?\s*(.+?)(?:\n|$)",
        ],
        texto,
    )


def extraer_datos_pdf_rimac(
    pdf_path: str | Path,
    aviso_limpio_hint: str | None = None,
    aviso_original_hint: str | None = None,
    poliza_hint: str | None = None,
    producto_txt_hint: str | None = None,
) -> RimacPdfData:
    texto = extraer_texto_pdf(pdf_path)

    aviso_raw = None
    if aviso_limpio_hint and aviso_en_texto_rimac(texto, aviso_limpio_hint, aviso_original_hint):
        aviso_raw = aviso_original_hint or aviso_limpio_hint
    else:
        aviso_raw = buscar_valor(
            [
                r"Documento\s*[:#]?\s*((?:LQ|CC)\s*-?\s*\d+)",
                r"Aviso(?:\s+de)?\s+Cobranza\s*[:#]?\s*((?:LQ|CC)?\s*-?\s*\d+)",
                r"\b(?:LQ|CC)\s*-?\s*(\d{6,})",
            ],
            texto,
        )

    if not aviso_raw:
        raise ValueError("No se pudo extraer aviso del PDF Rímac.")

    aviso_original, aviso_limpio = normalizar_aviso_rimac(aviso_raw)

    poliza_certf = poliza_hint or buscar_valor(
        [
            r"P[oó]liza\s*[:#]?\s*([A-Za-z0-9-]+)",
            r"Nro\.?\s*P[oó]liza\s*[:#]?\s*([A-Za-z0-9-]+)",
            r"Contrato\s*[:#]?\s*([A-Za-z0-9-]+)",
        ],
        texto,
    )

    if not poliza_certf:
        raise ValueError("No se pudo extraer póliza/contrato del PDF Rímac.")
    if not poliza_hint:
        # Boleta: "POLIZA : 4007-71167" -> 71167 (sin el código de producto ni ceros).
        partes = re.fullmatch(r"\d{3,5}-(\d{3,})", poliza_certf)
        if partes:
            poliza_certf = partes.group(1)
        poliza_certf = normalizar_poliza_rimac(poliza_certf)

    # Boleta/factura Rímac: los datos del cliente se leen mejor con el texto en columnas.
    try:
        texto_layout = extract_pdf_text(Path(pdf_path), mode="layout")
    except Exception:
        texto_layout = ""

    fecha_emision = buscar_fecha(
        [
            # Boleta: "FECHA Y HORA DE EMISIÓN : 08/10/2026 12:50:05".
            rf"FECHA\s+Y\s+HORA\s+DE\s+EMISI.N\s*:\s*({FECHA_RIMAC_RE})",
            rf"Fecha\s+Emisi[oó]n\s*[:#]?\s*({FECHA_RIMAC_RE})",
            rf"F\.\s*Emisi[oó]n\s*[:#]?\s*({FECHA_RIMAC_RE})",
            rf"FECHA\s*[:#]?\s*({FECHA_RIMAC_RE})",
            rf"Lima,?\s*({FECHA_RIMAC_LITERAL_RE})",
            rf"([0-9]{{1,2}}\s+de\s+[A-Za-zÁÉÍÓÚáéíóúÑñ]+\s+de(?:l)?\s+[0-9]{{4}})",
        ],
        texto,
    )

    vigencia_inicio, vigencia_fin = extraer_vigencia_rimac(texto)

    ramo_pdf = extraer_ramo_pdf(texto)
    cobertura_pdf = extraer_cobertura_pdf(texto)
    ramo, producto = inferir_ramo_producto_rimac(
        producto_txt=producto_txt_hint,
        ramo_pdf=ramo_pdf,
        cobertura_pdf=cobertura_pdf,
        texto_pdf=texto,
    )

    # Boleta: "NOMBRE / RAZÓN :RAMOS DIAZ LUIS ALBERTO (4495740)".
    cliente = buscar_valor(
        [r"NOMBRE\s*/\s*RAZ.N(?:\s+SOCIAL)?\s*:\s*([^\n]+?)(?:\s*\(\d+\))?\s*(?:\n|$)"],
        texto_layout,
    ) or buscar_valor(
        [
            r"Cliente\s*[:#]?\s*(.+?)(?:\s+DNI/RUC|\s+RUC|\n)",
            r"Contratante\s*[:#]?\s*(.+?)(?:\s+DNI/RUC|\s+RUC|\n)",
        ],
        texto,
    )

    # Boleta: "DOC. IDENTIDAD :DNI 02576378". El RUC de Rímac (emisor) nunca es el del cliente.
    ruc = buscar_valor(
        [r"DOC\.?\s*IDENTIDAD\s*:\s*(?:DNI|RUC|C\.?\s*E\.?)?\s*(\d{8,11})"],
        texto_layout,
    ) or next(
        (
            match.group(1)
            for patron in (
                r"DNI/RUC\s*[:#]?\s*(\d{8,11})",
                r"R\.\s*U\.\s*C\.?(?:\s+No\.)?\s*[:#]?\s*(\d{8,11})",
                r"RUC\s*[:#]?\s*(\d{11})",
            )
            for match in re.finditer(patron, texto, re.IGNORECASE)
            if match.group(1) != RUC_RIMAC
        ),
        None,
    )

    prima_total = convertir_float(
        buscar_valor(
            [
                r"Prima\s+Comercial\s+Total.*?[:#]\s*(-?[\d.,]+)",
                r"Prima\s+Total.*?[:#]\s*(-?[\d.,]+)",
                r"TOTAL\s*[:#]?\s*(-?[\d.,]+)",
            ],
            texto,
        )
    )
    prima_neta = convertir_float(
        buscar_valor(
            [
                r"(?:^|\n)\s*Prima\s+Comercial\s*[:#]\s*(-?[\d.,]+)",
                r"(?:^|\n)\s*Prima\s+Neta\s*[:#]\s*(-?[\d.,]+)",
                r"(?:^|\n)\s*Prima\s+Afecta\s*[:#]\s*(-?[\d.,]+)",
                r"(?:^|\n)\s*Importe\s+Prima\s*[:#]\s*(-?[\d.,]+)",
            ],
            texto,
        )
    )

    if prima_neta is None:
        # Boleta/factura: valor sin IGV = Importe Total - I.G.V.
        moneda_re = r"(?:S/\.?|US\$|\$)?"
        total_boleta = convertir_float(
            buscar_valor([rf"IMPORTE\s+TOTAL\s*{moneda_re}\s*(-?[\d.,]+)"], texto)
        )
        igv_boleta = convertir_float(
            buscar_valor([rf"I\.\s*G\.\s*V\.?\s*{moneda_re}\s*(-?[\d.,]+)"], texto)
        )
        if total_boleta is not None:
            prima_total = prima_total or total_boleta
            prima_neta = round(total_boleta - (igv_boleta or 0.0), 2)

    concepto = (
        cobertura_pdf
        or ramo_pdf
        or producto_txt_hint
        or buscar_valor([r"PRODUCTO\s*:\s*([^\n]+?)\s*(?:\n|$)"], texto)
    )

    datos = RimacPdfData(
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        poliza_certf=poliza_certf,
        fecha_emision=fecha_emision,
        vigencia_inicio=vigencia_inicio,
        vigencia_fin=vigencia_fin,
        compania=COMPANIA_RIMAC_SEGUROS,
        ramo=ramo,
        producto=producto,
        concepto=concepto,
        cliente=cliente,
        ruc=ruc,
        moneda=detectar_moneda_pdf(texto),
        prima_neta=prima_neta,
        prima_total=prima_total,
    )

    logger.success(f"Datos PDF Rímac extraídos: {datos}")
    return datos


def nombre_pdf_rimac(poliza_certf: str, aviso_limpio: str) -> str:
    return f"{poliza_certf}_{aviso_limpio}.pdf"
