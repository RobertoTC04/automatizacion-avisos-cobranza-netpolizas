import re
import unicodedata
from dataclasses import replace
from pathlib import Path

from app.core.logger import logger
from app.core.number_parser import parse_decimal_number
from app.models.pacifico import (
    COMPANIA_PACIFICO_EPS,
    COMPANIA_PACIFICO_SEGUROS,
    PacificoRecord,
    RUC_PACIFICO_EPS,
    RUC_PACIFICO_SEGUROS,
)


DEFAULT_PACIFICO_INPUT_PATH = Path("data/input/pacifico.txt")


def normalizar_texto(valor: str | None) -> str:
    if not valor:
        return ""
    valor = unicodedata.normalize("NFKD", str(valor))
    valor = "".join(c for c in valor if not unicodedata.combining(c))
    valor = re.sub(r"\s+", " ", valor)
    return valor.strip().upper()


def convertir_float(valor: str | None) -> float:
    return parse_decimal_number(valor)

def normalizar_aviso_pacifico(aviso_raw: str) -> tuple[str, str]:

    match = re.search(r"(\d{3,})", str(aviso_raw))
    if not match:
        raise ValueError(f"No se pudo normalizar aviso Pacífico: {aviso_raw}")

    aviso_limpio = match.group(1)
    return aviso_limpio, aviso_limpio


def detectar_compania_desde_texto(texto: str) -> tuple[str, str | None]:
    normalizado = normalizar_texto(texto)

    if RUC_PACIFICO_EPS in normalizado or "ENTIDAD PRESTADORA DE SALUD" in normalizado:
        return COMPANIA_PACIFICO_EPS, RUC_PACIFICO_EPS

    if RUC_PACIFICO_SEGUROS in normalizado or "COMPANIA DE SEGUROS Y REASEGUROS" in normalizado:
        return COMPANIA_PACIFICO_SEGUROS, RUC_PACIFICO_SEGUROS

    return COMPANIA_PACIFICO_SEGUROS, None


def dividir_texto_por_compania(texto: str) -> list[tuple[str, str | None, str]]:

    patron = re.compile(
        r"Recibimos\s+de\s+(PAC[IÍ]FICO\s+COMPA[NÑ][IÍ]A\s+DE\s+SEGUROS\s+Y\s+REASEGUROS|PACIFICO\s+S\.A\.\s+Entidad\s+Prestadora\s+de\s+Salud)"
        r"\s*\(\s*RUC\s*(\d{11})\s*\)",
        re.IGNORECASE,
    )

    matches = list(patron.finditer(texto))
    if not matches:
        compania, ruc = detectar_compania_desde_texto(texto)
        return [(compania, ruc, texto)]

    secciones: list[tuple[str, str | None, str]] = []

    for index, match in enumerate(matches):
        inicio = match.start()
        fin = matches[index + 1].start() if index + 1 < len(matches) else len(texto)
        bloque = texto[inicio:fin]
        ruc = match.group(2)
        compania = COMPANIA_PACIFICO_EPS if ruc == RUC_PACIFICO_EPS else COMPANIA_PACIFICO_SEGUROS
        secciones.append((compania, ruc, bloque))

    return secciones


def inferir_ramo_producto_pacifico(
    compania: str,
    prod: str | None = None,
    ram: str | None = None,
    concepto: str | None = None,
    texto_pdf: str | None = None,
) -> tuple[str | None, str | None]:

    texto = normalizar_texto(" ".join(v or "" for v in [prod, ram, concepto, texto_pdf]))
    compania_norm = normalizar_texto(compania)

    if "EPS" in compania_norm:
        if "SCTR" in texto or normalizar_texto(ram) == "SCTR":
            return "SCTR", "SALUD"
        return None, None

    if "VIDA LEY" in texto or "D.L.688" in texto or "DL 688" in texto:
        # En NetPolizas, Vida Ley puede tener 3 productos separados:
        # EMPLEADOS, OBREROS, EMPLEADOS / OBREROS.                      IMPORTATE!!! LEER BIEN ESTO! PORQUE HAY VARIOS CODES EN PACIFICO
        # Se debe inferir desde el TXT/PDF y no forzar siempre el mixto.
        tiene_empleados = "EMPLEADOS" in texto or "EMPLEADO" in texto
        tiene_obreros = "OBREROS" in texto or "OBRERO" in texto

        if tiene_empleados and tiene_obreros:
            return "VIDA - LEY", "EMPLEADOS / OBREROS"
        if tiene_empleados:
            return "VIDA - LEY", "EMPLEADOS"
        if tiene_obreros:
            return "VIDA - LEY", "OBREROS"

        return "VIDA - LEY", None

    # SCTR Pensión: en la liquidación "ACCIDENTES DE TRABAJO (PENSIONES)";
    # en la factura del aviso, columna RAMO "62 - Acc. de Trabajo".
    if "ACCIDENTES DE TRABAJO" in texto and "PENSION" in texto:
        return "SCTR", "PENSION | SCTR - Pensiones"
    if re.search(r"\b62\s*-\s*ACC\.?\s*DE\s*TRABAJO", texto):
        return "SCTR", "PENSION | SCTR - Pensiones"

    # Accidentes Personales: liquidación Ram ACPE / Prod VACC; en la factura del
    # aviso "SEGURO DE ACCIDENTES GRUPAL". No se usa la palabra ACCIDENTES sola
    # porque también aparece en SCTR (Acc. de Trabajo).
    if re.search(r"\b(?:ACPE|VACC)\b", texto) or "SEGURO DE ACCIDENTES GRUPAL" in texto:
        return "ACCIDENTES PERSONALES", "ACCIDENTES PERSONALES"

    # Transportes: liquidación Ram TRCA (Prod TRAN); en el aviso de cobranza
    # "TRANSPORTES - CARGA ABIERTA".
    codigos = {normalizar_texto(ram), normalizar_texto(prod)}
    if re.search(r"\bTRCA\b", texto) or "TRAN" in codigos or re.search(r"TRANSPORTES\s*-\s*CARGA", texto):
        return "TRANSPORTES", "CARGA ABIERTA"

    # Patrimonial: liquidación Ram ELPA / Prod TREC.
    if re.search(r"\b(?:ELPA|TREC)\b", texto):
        return "PATRIMONIAL", "PATRIMONIAL"

    # Formación laboral (practicantes): liquidación Ram AMED / Prod FOLA.
    if re.search(r"\bFOLA\b", texto):
        return "FORMACION LABORAL", "PRACTICANTES"

    if re.search(r"\bAM05\b", texto):
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "RED PREFERENTE"

    if re.search(r"\bMSLD\b", texto):
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "MULTISALUD"

    # CANN = Oncológico Nacional.
    if re.search(r"\bCANN\b", texto):
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "ONCOLOGICO NACIONAL"

    # AM17 es Esencial Plus; AM15 es Salud Esencial (aviso 74918253).
    if re.search(r"\bAM17\b", texto):
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "ESENCIAL PLUS"
    if re.search(r"\bAM15\b", texto):
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "SALUD ESENCIAL"

    # Código no conocido: se reconoce por el nombre del plan que trae el PDF.
    if "ESENCIAL PLUS" in texto:
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "ESENCIAL PLUS"
    if "SALUD ESENCIAL" in texto:
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "SALUD ESENCIAL"
    if "RED PREFERENTE" in texto:
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "RED PREFERENTE"
    if "MULTISALUD" in texto:
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "MULTISALUD"
    if "ONCOLOGICO NACIONAL" in texto:
        return "ASISTENCIA MEDICA FAMILIAR | SALUD", "ONCOLOGICO NACIONAL"

    # MI01 = Multiriesgo, pero puede ser EMPRESARIAL o PYME: el producto se pregunta.
    if re.search(r"\bMI01\b", texto):
        return "MULTIRIESGO", None

    # Pacífico Hogar / Domiciliario. DOMI llega normalmente en la columna RAM
    # del TXT, mientras que el PDF puede describirlo como "SEGURO DE HOGAR".
    # Ambos identificadores apuntan al mismo ramo/producto en NetPólizas.
    if re.search(r"\bDOMI\b", texto) or "SEGURO DE HOGAR" in texto:
        return "DOMICILIARIO", "HOGAR"

    # Vehicular: la columna RAM de la liquidación trae "AUTO" (ej. prod VM12).
    # VM12 (o el PDF dice AUTO MODULAR) = Auto Modular; con otro código VM el
    # producto se pregunta en pantalla.
    if normalizar_texto(ram) == "AUTO" or re.search(r"VM\d{2}", texto) or "AUTO MODULAR" in texto:
        producto_auto = "AUTO MODULAR" if re.search(r"\bVM12\b", texto) or "AUTO MODULAR" in texto else None
        return "VEHICULOS / AUTOMOVILES | VEHICULAR", producto_auto

    # SOAT (liquidación Ram SOAT / Prod SOAT). Va después de vehicular porque una
    # póliza de auto puede mencionar el SOAT en su texto.
    if "SOAT" in codigos or re.search(r"\bSOAT\b", normalizar_texto(concepto)):
        return "SOAT", "SOAT"

    if "SCTR" in texto and ("PENSION" in texto or "PENSIONES" in texto):
        return "SCTR", "PENSION | SCTR - Pensiones"

    if "SCTR" in texto and "SALUD" in texto:
        return "SCTR", "SALUD"

    return None, None


def _lineas_candidatas(texto: str) -> list[list[str]]:
    """Agrupa cada registro con sus líneas continuadas: [línea principal, continuaciones...]."""

    registros_logicos: list[list[str]] = []
    grupo: list[str] | None = None

    for linea in texto.splitlines():
        limpia = " ".join(linea.strip().split())
        if not limpia:
            continue
        if _es_encabezado_o_ruido(limpia):
            continue

        if _parece_inicio_registro_pacifico(limpia):
            if grupo:
                registros_logicos.append(grupo)
            grupo = [limpia]
            continue

        # Línea continuada de un registro partido. Si no hay registro abierto, se
        # ignora porque probablemente es texto descriptivo, encabezado residual o pie.
        if grupo:
            grupo.append(limpia)

    if grupo:
        registros_logicos.append(grupo)

    return registros_logicos


def _completar_con_continuacion(registro: PacificoRecord, continuacion: str) -> PacificoRecord:
    """Agrega al registro el texto que, al copiar del PDF, quedó en la línea de abajo.

    Ej.: "ACCIDENTES DE TRABAJO" + "(PENSIONES)" o un nombre de contratante largo.
    """
    continuacion = continuacion.strip()
    if not continuacion:
        return registro

    normalizada = normalizar_texto(continuacion)
    prod, cliente = registro.prod, registro.cliente
    if continuacion.startswith("(") or "PENSION" in normalizada or "SALUD" in normalizada:
        prod = f"{prod or ''} {continuacion}".strip()
    elif cliente:
        cliente = f"{cliente} {continuacion}".strip()
    else:
        prod = f"{prod or ''} {continuacion}".strip()

    ramo, producto = inferir_ramo_producto_pacifico(
        registro.compania,
        prod=prod,
        ram=registro.ram,
        concepto=registro.concepto or registro.tipo_movimiento,
    )
    return replace(
        registro,
        prod=prod,
        cliente=cliente,
        ramo=ramo or registro.ramo,
        producto=producto or registro.producto,
    )


def _parece_inicio_registro_pacifico(linea: str) -> bool:
    """
    Un registro de liquidación inicia con It. (1, 2, 10, etc.).

    No consideramos como inicio números largos como pólizas (24068318), porque
    esos pueden aparecer en la línea continuada cuando el producto vino partido.
    """
    return bool(re.match(r"^\d{1,3}\s+", linea.strip()))


def _es_encabezado_o_ruido(linea: str) -> bool:
    normalizada = normalizar_texto(linea)

    encabezados_exactos = {
        "IT",
        "IT.",
        "PROD",
        "PROD.",
        "NRO",
        "NRO.",
        "POLIZA",
        "POLIZA AVCOB RAM DOCUMENTO CONCEPTO F.PAGO PRIMA AFECTA %COM. MONTO",
        "CONTRATANTE",
        "FECHA",
        "MOVIMIENTO",
        "TIPO",
        "AVISO",
        "COBRANZA",
        "FECHA PAGO",
        "AV.COB",
        "RAM",
        "DOC",
        "DOCUMENTO",
        "CONCEPTO",
        "F.PAGO",
        "MONTO",
        "COMERCIAL",
    }
    if normalizada in encabezados_exactos:
        return True

    ruido = [
        "RECIBIMOS DE",
        "IMPORTE CORRESPONDIENTE",
        "UGCPEP02",
        "POLIZA AVCOB",
        "PROD POLIZA",
        "PROD. NRO.",
        "NRO. POLIZA",
        "CONTRATANTE FECHA",
        "FECHA MOVIMIENTO",
        "TIPO MOVIMIENTO",
        "AVISO COBRANZA",
        "FECHA PAGO AV.COB",
        "PRIMA COMERCIAL",
        "PRIMA AFECTA",
        "PRIMA NETA",
        "%COM",
        "%COMISION",
        "MONTO COM",
        "IMPORTE COMISION",
        # Pie de la preliquidación: no es parte del último registro.
        "SALDO ANTERIOR",
        "MONTO IMPONIBLE",
        "IMPUESTO GENERAL",
        "NETO A PAGAR",
    ]
    return any(fragmento in normalizada for fragmento in ruido)


def extraer_registros_pacifico_desde_texto(texto: str) -> list[PacificoRecord]:
    registros: list[PacificoRecord] = []

    for compania, compania_ruc, bloque in dividir_texto_por_compania(texto):
        for grupo in _lineas_candidatas(bloque):
            registro = _parsear_linea_pacifico(" ".join(grupo), compania, compania_ruc)
            if not registro and len(grupo) > 1:
                # Al copiar del PDF la continuación (ej. "(PENSIONES)") queda después
                # de los montos: se lee la línea principal y se le agrega lo demás.
                registro = _parsear_linea_pacifico(grupo[0], compania, compania_ruc)
                if registro:
                    registro = _completar_con_continuacion(registro, " ".join(grupo[1:]))
            if registro:
                registros.append(registro)

    logger.success(f"Registros Pacífico extraídos desde texto: {len(registros)}")
    return registros


def extraer_registros_pacifico_desde_archivo(
    txt_path: str | Path = DEFAULT_PACIFICO_INPUT_PATH,
    encoding: str = "utf-8",
) -> list[PacificoRecord]:
    path = Path(txt_path)

    if not path.exists():
        raise FileNotFoundError(
            f"No existe el TXT Pacífico: {path}. "
            "Crea data/input/pacifico.txt y pega ahí el texto de Pacífico."
        )

    texto = path.read_text(encoding=encoding)
    return extraer_registros_pacifico_desde_texto(texto)


def _parsear_linea_pacifico(
    linea: str,
    compania: str,
    compania_ruc: str | None,
) -> PacificoRecord | None:
    for parser in (
        _parsear_formato_1_prod_poliza_avcob,
        _parsear_formato_2_prod_poliza_contratante,
        _parsear_formato_3_eps_poliza_avcob,
    ):
        try:
            registro = parser(linea, compania, compania_ruc)
        except ValueError as exc:
            logger.warning(f"Línea Pacífico descartada por formato inválido: {linea} | {exc}")
            continue

        if registro:
            return registro

    return None


def _parsear_formato_1_prod_poliza_avcob(
    linea: str,
    compania: str,
    compania_ruc: str | None,
) -> PacificoRecord | None:

    patron = re.compile(
        r"^(?P<it>\d+)\s+"
        r"(?P<left>.+?)\s+"
        r"(?P<fecha_pago>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<prima_comercial>-?[\d.,]+)\s+"
        r"(?P<prima_afecta>-?[\d.,]+)\s+"
        r"(?P<comision>-?[\d.,]+)\s+"
        r"(?P<monto>-?[\d.,]+)$",
        re.IGNORECASE,
    )
    match = patron.match(linea)
    if not match:
        return None

    partes = _separar_formato_1_left(match.group("left"))
    if not partes:
        return None

    prod, poliza, aviso, ram, documento, concepto = partes
    aviso_original, aviso_limpio = normalizar_aviso_pacifico(aviso)
    ramo, producto = inferir_ramo_producto_pacifico(compania, prod=prod, ram=ram, concepto=concepto)

    return PacificoRecord(
        it=match.group("it"),
        prod=prod,
        poliza_certf=poliza,
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        ram=ram,
        documento_legal=documento,
        concepto=concepto,
        fecha_pago=match.group("fecha_pago"),
        prima_neta=convertir_float(match.group("prima_afecta")),
        comision=convertir_float(match.group("comision")),
        monto_comision=convertir_float(match.group("monto")),
        compania=compania,
        compania_ruc=compania_ruc,
        ramo=ramo,
        producto=producto,
    )


def _separar_formato_1_left(valor: str) -> tuple[str, str, str, str | None, str | None, str | None] | None:

    tokens = valor.split()
    if len(tokens) < 4:
        return None

    poliza_idx = None
    for idx, token in enumerate(tokens):
        if re.fullmatch(r"[A-Za-z0-9-]*\d{4,}[A-Za-z0-9-]*", token):
            poliza_idx = idx
            break

    if poliza_idx is None or poliza_idx == 0 or poliza_idx + 1 >= len(tokens):
        return None

    aviso_idx = poliza_idx + 1
    prod = " ".join(tokens[:poliza_idx]).strip()
    poliza = tokens[poliza_idx]
    aviso = tokens[aviso_idx]
    ram = tokens[aviso_idx + 1] if aviso_idx + 1 < len(tokens) else None
    documento = tokens[aviso_idx + 2] if aviso_idx + 2 < len(tokens) else None
    concepto = " ".join(tokens[aviso_idx + 3 :]).strip() or None

    if not prod or not poliza or not aviso:
        return None

    return prod, poliza, aviso, ram, documento, concepto

def _parsear_formato_2_prod_poliza_contratante(
    linea: str,
    compania: str,
    compania_ruc: str | None,
) -> PacificoRecord | None:

    patron = re.compile(
        r"^(?P<it>\d+)\s+"
        r"(?P<antes_fecha>.+?)\s+"
        r"(?P<fecha_movimiento>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<tipo_movimiento>.+?)\s+"
        r"(?P<aviso>\d{3,})\s+"
        r"(?P<fecha_pago>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<prima_neta>-?[\d.,]+)\s+"
        r"(?P<comision>-?[\d.,]+)\s+"
        r"(?P<monto>-?[\d.,]+)$",
        re.IGNORECASE,
    )
    match = patron.match(linea)
    if not match:
        return None

    antes_fecha = match.group("antes_fecha")
    split = _separar_prod_poliza_cliente(antes_fecha)
    if not split:
        return None

    prod, poliza, cliente = split
    aviso_original, aviso_limpio = normalizar_aviso_pacifico(match.group("aviso"))
    ramo, producto = inferir_ramo_producto_pacifico(compania, prod=prod, concepto=match.group("tipo_movimiento"))

    return PacificoRecord(
        it=match.group("it"),
        prod=prod,
        poliza_certf=poliza,
        cliente=cliente,
        fecha_movimiento=match.group("fecha_movimiento"),
        tipo_movimiento=" ".join(match.group("tipo_movimiento").split()),
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        fecha_pago=match.group("fecha_pago"),
        prima_neta=convertir_float(match.group("prima_neta")),
        comision=convertir_float(match.group("comision")),
        monto_comision=convertir_float(match.group("monto")),
        compania=compania,
        compania_ruc=compania_ruc,
        ramo=ramo,
        producto=producto,
    )


def _parsear_formato_3_eps_poliza_avcob(
    linea: str,
    compania: str,
    compania_ruc: str | None,
) -> PacificoRecord | None:

    patron = re.compile(
        r"^(?P<it>\d+)\s+"
        r"(?P<cuerpo>.+?)\s+"
        r"(?P<fecha_pago>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<prima_afecta>-?[\d.,]+)"
        r"(?:\s+\([^)]*\))?\s+"
        r"(?P<comision>-?[\d.,]+)\s*%?\s+"
        r"(?P<monto>-?[\d.,]+)$",
        re.IGNORECASE,
    )
    match = patron.match(linea)
    if not match:
        return None

    partes = _separar_cuerpo_formato_eps(match.group("cuerpo"))
    if not partes:
        return None

    poliza, aviso, ram, documento, concepto = partes
    aviso_original, aviso_limpio = normalizar_aviso_pacifico(aviso)

    # Preliquidación EPS: la póliza viene como "SCTR - 12345"; en NetPolizas
    # es solo el número. El prefijo queda como producto de origen (prod).
    prod = None
    prefijo = re.fullmatch(r"(?P<prod>[A-Z]+)\s*-\s*(?P<numero>\d+)", poliza, flags=re.IGNORECASE)
    if prefijo:
        prod, poliza = prefijo.group("prod").upper(), prefijo.group("numero")

    # El Concepto trae el cliente: "1/1 SERVICIOS INDUSTRIALES DEMO SAC".
    cliente = re.sub(r"^\d+\s*/\s*\d+\s+", "", concepto or "").strip() or None

    compania_efectiva = compania
    ruc_efectivo = compania_ruc
    if compania_ruc is None:
        compania_efectiva = COMPANIA_PACIFICO_EPS
        ruc_efectivo = RUC_PACIFICO_EPS

    ramo, producto = inferir_ramo_producto_pacifico(
        compania_efectiva,
        ram=ram,
        concepto=concepto,
    )

    return PacificoRecord(
        it=match.group("it"),
        prod=prod,
        poliza_certf=poliza,
        cliente=cliente,
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        ram=ram,
        documento_legal=documento,
        concepto=concepto,
        fecha_pago=match.group("fecha_pago"),
        prima_neta=convertir_float(match.group("prima_afecta")),
        comision=convertir_float(match.group("comision")),
        monto_comision=convertir_float(match.group("monto")),
        compania=compania_efectiva,
        compania_ruc=ruc_efectivo,
        ramo=ramo,
        producto=producto,
    )


def _separar_cuerpo_formato_eps(
    cuerpo: str,
) -> tuple[str, str, str, str, str] | None:

    documento_matches = list(re.finditer(
        r"(?<!\w)(?P<documento>[A-Z]{1,3}\s*-\s*[A-Z0-9]{4,})(?!\w)",
        cuerpo,
        flags=re.IGNORECASE,
    ))
    documento_match = documento_matches[-1] if documento_matches else None
    if not documento_match:
        return None

    izquierda = cuerpo[:documento_match.start()].strip()
    concepto = cuerpo[documento_match.end():].strip()
    if not izquierda or not concepto:
        return None

    prefijo_match = re.match(
        r"^(?P<poliza>.+?)\s+"
        r"(?P<aviso>\d{5,12})\s+"
        r"(?P<ram>[A-Z][A-Z0-9./-]*)$",
        izquierda,
        flags=re.IGNORECASE,
    )
    if not prefijo_match:
        return None

    poliza = re.sub(r"\s*-\s*", "-", prefijo_match.group("poliza")).strip()
    poliza = re.sub(r"\s+", " ", poliza)
    aviso = prefijo_match.group("aviso")
    ram = prefijo_match.group("ram").upper()
    documento = re.sub(
        r"\s*-\s*",
        "-",
        documento_match.group("documento"),
    ).upper()
    concepto = re.sub(r"\s+", " ", concepto).strip()

    if not poliza or not aviso or not ram or not documento or not concepto:
        return None

    return poliza, aviso, ram, documento, concepto


def _crear_record_desde_match(
    match: re.Match,
    compania: str,
    compania_ruc: str | None,
    prima_field: str,
) -> PacificoRecord:
    aviso_original, aviso_limpio = normalizar_aviso_pacifico(match.group("aviso"))
    prod = match.groupdict().get("prod")
    ram = match.groupdict().get("ram")
    concepto = " ".join((match.groupdict().get("concepto") or "").split())
    ramo, producto = inferir_ramo_producto_pacifico(compania, prod=prod, ram=ram, concepto=concepto)

    return PacificoRecord(
        it=match.groupdict().get("it"),
        prod=prod,
        poliza_certf=match.group("poliza"),
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        ram=ram,
        documento_legal=" ".join((match.groupdict().get("doc") or "").split()) or None,
        concepto=concepto,
        fecha_pago=match.group("fecha_pago"),
        prima_neta=convertir_float(match.group(prima_field)),
        comision=convertir_float(match.group("comision")),
        monto_comision=convertir_float(match.group("monto")),
        compania=compania,
        compania_ruc=compania_ruc,
        ramo=ramo,
        producto=producto,
    )


def _separar_prod_poliza_cliente(valor: str) -> tuple[str, str, str | None] | None:

    tokens = valor.split()
    for index, token in enumerate(tokens):
        if re.fullmatch(r"[A-Za-z0-9-]*\d{4,}[A-Za-z0-9-]*", token):
            prod = " ".join(tokens[:index]).strip()
            poliza = token.strip()
            cliente = " ".join(tokens[index + 1 :]).strip() or None
            if prod and poliza:
                return prod, poliza, cliente
    return None


def completar_record_con_pdf(record: PacificoRecord, ramo: str | None = None, producto: str | None = None) -> PacificoRecord:

    return replace(
        record,
        ramo=ramo or record.ramo,
        producto=producto or record.producto,
    )
