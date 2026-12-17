import re
import unicodedata
from pathlib import Path

from app.core.logger import logger
from app.core.number_parser import parse_decimal_number
from app.models.rimac import COMPANIA_RIMAC_SEGUROS, RimacRecord


DEFAULT_RIMAC_INPUT_PATH = Path("data/input/rimac.txt")


PRODUCTOS_RIMAC = [
    "S.C.T.R. - PENS",
    "SCTR - PENS",
    "SCTR PENS",
    "S.C.T.R. PENS",
    "SALUD RED MÉDIC",
    "SALUD RED MEDIC",
    "SALUD FLEXIBLE",
    "SALUD RED PREFE",
    "SALUD RED PREFERENTE",
    "CAR",
    "VIDA LEY D.L. 6",
    "VIDA LEY D.L. 688",
    "VIDA LEY DL 688",
    "VIDALEYRE",
]


def normalizar_texto(valor: str | None) -> str:
    if not valor:
        return ""
    valor = unicodedata.normalize("NFKD", str(valor))
    valor = "".join(c for c in valor if not unicodedata.combining(c))
    valor = re.sub(r"\s+", " ", valor)
    return valor.strip().upper()


def convertir_float(valor: str | None) -> float:
    return parse_decimal_number(valor)

def normalizar_aviso_rimac(aviso_raw: str) -> tuple[str, str]:
    raw = " ".join(str(aviso_raw).strip().split())
    match = re.search(r"(?:[A-Z]{2})?\s*-?\s*(\d+)", raw, re.IGNORECASE)
    if not match:
        raise ValueError(f"No se pudo normalizar aviso Rímac: {aviso_raw}")

    aviso_limpio = match.group(1)
    prefijo = re.match(r"\s*([A-Z]{2})", raw, re.IGNORECASE)
    if prefijo:
        aviso_original = f"{prefijo.group(1).upper()}-{aviso_limpio}"
    else:
        aviso_original = aviso_limpio
    return aviso_original, aviso_limpio


def inferir_ramo_producto_rimac(
    producto_txt: str | None = None,
    ramo_pdf: str | None = None,
    cobertura_pdf: str | None = None,
    concepto: str | None = None,
    texto_pdf: str | None = None,
) -> tuple[str | None, str | None]:
    combinado = " ".join(
        normalizar_texto(v)
        for v in (producto_txt, ramo_pdf, cobertura_pdf, concepto, texto_pdf)
        if v
    )

    if not combinado:
        return None, None

    if "SALUD FLEXIBLE" in combinado:
        return "SALUD EPS", "PLAN PLUS"

    if "SALUD RED MEDIC" in combinado or "SALUD RED MED" in combinado:
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "RED MEDICA"

    if "S.C.T.R" in combinado or "SCTR" in combinado:
        if "PENSION" in combinado or "PENS" in combinado:
            return "SCTR", "PENSION | SCTR - Pensiones"
        if "SALUD" in combinado:
            return "SCTR", "SALUD"
        return "SCTR", None

    if "PENSION" in combinado or "PENS" in combinado:
        return "SCTR", "PENSION | SCTR - Pensiones"

    if "VIDA LEY" in combinado or "VIDALEY" in combinado or "D.L. 688" in combinado or "DL 688" in combinado:
        if "VIDALEYRE" in combinado:
            producto = "EMPLEADOS"
        elif "OBRER" in combinado and "EMPLE" in combinado:
            producto = "EMPLEADOS / OBREROS"
        elif "OBRER" in combinado:
            producto = "OBREROS"
        elif "EMPLE" in combinado:
            producto = "EMPLEADOS"
        else:
            producto = "EMPLEADOS / OBREROS"
        return "VIDA - LEY", producto

    return None, None


def _es_encabezado_o_ruido(linea: str) -> bool:
    normalizada = normalizar_texto(linea)
    if not normalizada:
        return True

    fragmentos_ruido = (
        "PRODUCTO POLIZA CLIENTE DOCUMENTO",
        "PRODUCTO POLIZA CLIENTE",
        "DOC.SUNAT",
        "DOC SUNAT",
        "FECHA PAGO",
        "PORCENT",
        "COMISION",
        "PRIMA COMISION",
        "TOTAL",
        "UGC",
        "PAGO",
    )
    return any(fragmento in normalizada for fragmento in fragmentos_ruido)


def _lineas_logicas(texto: str) -> list[str]:
    lineas = [" ".join(linea.split()) for linea in texto.splitlines()]
    registros: list[str] = []
    buffer = ""

    fin_comision = re.compile(
        r"\bCOMI\s+\d{2}/\d{2}/\d{4}\s+-?[\d.,]+\s+-?[\d.,]+\s+-?[\d.,]+\s*$",
        re.IGNORECASE,
    )
    fin_devolucion = re.compile(
        r"\bEXTR\s+-[\d.,]+\s*$",
        re.IGNORECASE,
    )

    for linea in lineas:
        if not linea or _es_encabezado_o_ruido(linea):
            continue

        buffer = f"{buffer} {linea}".strip() if buffer else linea

        if fin_comision.search(buffer) or fin_devolucion.search(buffer):
            registros.append(buffer)
            buffer = ""

    if buffer:
        logger.warning(f"Bloque Rímac incompleto al final del texto: {buffer}")
        registros.append(buffer)

    return registros

def _detectar_producto_inicio(linea: str) -> tuple[str, str] | None:
    normalizada = normalizar_texto(linea)

    productos_ordenados = sorted(PRODUCTOS_RIMAC, key=len, reverse=True)
    for producto in productos_ordenados:
        producto_norm = normalizar_texto(producto)
        if normalizada.startswith(producto_norm):
            return producto, linea[len(linea.split()[0]) :] if False else _quitar_prefijo_producto(linea, producto)

    return None


def _quitar_prefijo_producto(linea: str, producto: str) -> str:
    patron = re.compile(re.escape(producto), re.IGNORECASE)
    match = patron.search(linea)
    if match and match.start() == 0:
        return linea[match.end() :].strip()

    # Fallback sin acentos: consume el mismo número de tokens del producto.
    tokens_producto = producto.split()
    tokens_linea = linea.split()
    return " ".join(tokens_linea[len(tokens_producto) :]).strip()


def _es_poliza_token(token: str) -> bool:
    token = token.strip()
    return bool(
        re.fullmatch(r"00P\d+", token, re.IGNORECASE)
        or re.fullmatch(r"\d{7,}", token)
        or re.fullmatch(r"[A-Z]{0,3}\d{5,}", token, re.IGNORECASE)
        # RIMAC EPS: "00E0098311".
        or re.fullmatch(r"\d{1,3}[A-Z]\d{5,}", token, re.IGNORECASE)
    )


def normalizar_poliza_rimac(poliza: str) -> str:
    """En NetPolizas la póliza Rímac va sin los ceros iniciales.

    00E0098311 → E0098311 (RIMAC EPS) y 0000071167 → 71167.
    """
    poliza = poliza.strip()
    match = re.fullmatch(r"0+([A-OQ-Z]\d{5,})", poliza, re.IGNORECASE)
    if match:
        return match.group(1).upper()
    if poliza.isdigit() and poliza.startswith("0") and poliza.strip("0"):
        return poliza.lstrip("0")
    return poliza


def _separar_poliza_cliente(valor: str) -> tuple[str, str | None] | None:
    tokens = valor.split()
    if not tokens:
        return None

    # Caso: producto + poliza + cliente.
    if _es_poliza_token(tokens[0]):
        return tokens[0], " ".join(tokens[1:]).strip() or None

    # Caso OCR común: producto + cliente + poliza.
    for idx in range(len(tokens) - 1, -1, -1):
        if _es_poliza_token(tokens[idx]):
            poliza = tokens[idx]
            cliente = " ".join(tokens[:idx] + tokens[idx + 1 :]).strip() or None
            return poliza, cliente

    return None


def _inferir_producto_generico(linea: str) -> tuple[str, str] | None:
    tokens = linea.split()
    if len(tokens) < 2:
        return None
    # Producto no conocido de varias palabras ("SALUD DE ORO 0000071167 ..."):
    # todo lo que va antes de la póliza es el producto.
    for indice, token in enumerate(tokens[1:4], start=1):
        if re.fullmatch(r"\d{7,}", token):
            return " ".join(tokens[:indice]), " ".join(tokens[indice:])
    return tokens[0], " ".join(tokens[1:])


def _parsear_linea_rimac(linea: str) -> RimacRecord | None:
    producto_detectado = _detectar_producto_inicio(linea) or _inferir_producto_generico(linea)
    if not producto_detectado:
        logger.warning(f"Línea Rímac descartada porque no se pudo separar producto: {linea}")
        return None

    producto_txt, resto = producto_detectado
    patron_base = re.compile(
        r"^(?P<antes_aviso>.+?)\s+"
        r"(?P<aviso>(?:[A-Z]{2})\s*-?\s*\d+|\d{6,})\s+"
        r"(?P<doc_sunat>[A-Z]{1,3}-[A-Z0-9]+-\s*\d+)\s+"
        r"(?P<cola>.+)$",
        re.IGNORECASE,
    )
    match = patron_base.match(resto)
    if not match:
        logger.warning(f"Línea Rímac descartada por estructura base no reconocida: {linea}")
        return None

    split = _separar_poliza_cliente(match.group("antes_aviso"))
    if not split:
        logger.warning(f"Línea Rímac descartada porque no se encontró póliza: {linea}")
        return None

    cola = match.group("cola").strip()
    match_comi = re.fullmatch(
        r"(?P<tipo>COMI)\s+(?P<fecha_pago>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<prima>-?[\d.,]+)\s+(?P<comision>-?[\d.,]+)\s+(?P<monto>-?[\d.,]+)",
        cola,
        re.IGNORECASE,
    )
    match_extr = re.fullmatch(
        r"(?P<tipo>EXTR)\s+(?P<prima>-[\d.,]+)",
        cola,
        re.IGNORECASE,
    )

    if not match_comi and not match_extr:
        logger.warning(f"Línea Rímac descartada por cierre COMI/EXTR no reconocido: {linea}")
        return None

    poliza, cliente = split
    poliza = normalizar_poliza_rimac(poliza)
    aviso_original, aviso_limpio = normalizar_aviso_rimac(match.group("aviso"))
    ramo, producto = inferir_ramo_producto_rimac(producto_txt=producto_txt)

    if match_comi:
        tipo = match_comi.group("tipo").upper()
        fecha_pago = match_comi.group("fecha_pago")
        prima_neta = convertir_float(match_comi.group("prima"))
        comision = convertir_float(match_comi.group("comision"))
        monto_comision = convertir_float(match_comi.group("monto"))
    else:
        tipo = match_extr.group("tipo").upper()
        fecha_pago = ""
        prima_neta = convertir_float(match_extr.group("prima"))
        # El reporte resumido EXTR no informa porcentaje ni comisión. No se
        # inventan valores comerciales; la Trama usa prima y las fechas del PDF.
        comision = 0.0
        monto_comision = None

    return RimacRecord(
        producto_txt=producto_txt,
        poliza_certf=poliza,
        cliente=cliente,
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        documento_legal=" ".join(match.group("doc_sunat").replace("- ", "-").split()),
        tipo=tipo,
        fecha_pago=fecha_pago,
        prima_neta=prima_neta,
        comision=comision,
        monto_comision=monto_comision,
        compania=COMPANIA_RIMAC_SEGUROS,
        ramo=ramo,
        producto=producto,
    )

def extraer_registros_rimac_desde_texto(texto: str) -> list[RimacRecord]:
    registros: list[RimacRecord] = []

    for linea in _lineas_logicas(texto):
        registro = _parsear_linea_rimac(linea)
        if registro:
            registros.append(registro)

    logger.success(f"Registros Rímac extraídos desde texto: {len(registros)}")
    return registros


def extraer_registros_rimac_desde_archivo(
    txt_path: str | Path = DEFAULT_RIMAC_INPUT_PATH,
    encoding: str = "utf-8",
) -> list[RimacRecord]:
    path = Path(txt_path)
    if not path.exists():
        raise FileNotFoundError(
            f"No existe el TXT Rímac: {path}. Crea data/input/rimac.txt y pega ahí el texto de Rímac."
        )

    texto = path.read_text(encoding=encoding)
    return extraer_registros_rimac_desde_texto(texto)
