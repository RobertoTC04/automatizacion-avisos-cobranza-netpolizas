from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from app.core.number_parser import parse_decimal_number
from app.models.mapfre import MAPFRE_COMPANIES, MapfreRecord


DEFAULT_MAPFRE_INPUT_PATH = Path("data/input/mapfre.txt")
MAPFRE_POLICY_MAX_LENGTH = 13


def _ascii(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", value).strip().upper()


def convertir_float(value: str) -> float:
    return parse_decimal_number(value)

def normalizar_poliza_ocr(value: str) -> str:
    """Normaliza solo el bloque perteneciente a la póliza MAPFRE.

    En el OCR tabular puede llegar:
        5044800014979DEMO

    La póliza MAPFRE tiene hasta 13 posiciones. El texto del cliente que aparece
    pegado después de esas posiciones no debe convertirse a números.
    """

    raw = re.sub(r"[\s._-]+", "", str(value or "").upper())

    # Solo se aceptan números y confusiones OCR dentro del bloque numérico.
    # En cuanto empieza una letra no confundible, comienza el cliente.
    match = re.match(r"[0-9OQDIL|ZASGB]+", raw)
    if not match:
        return ""

    policy_block = match.group(0)[:MAPFRE_POLICY_MAX_LENGTH]

    table = str.maketrans({
        "O": "0",
        "Q": "0",
        "D": "0",
        "I": "1",
        "L": "1",
        "|": "1",
        "Z": "2",
        "A": "4",
        "S": "5",
        "G": "6",
        "B": "8",
    })
    corrected = policy_block.translate(table)
    return re.sub(r"\D", "", corrected)


def normalizar_aviso(value: str) -> tuple[str, str]:
    original = re.sub(r"\s+", "", str(value or "").strip())
    limpio = re.sub(r"\D", "", original)
    if not limpio:
        raise ValueError(f"Aviso MAPFRE inválido: {value}")
    return original, limpio


def detectar_moneda(*values: str | None) -> str | None:
    joined = " ".join(v or "" for v in values).upper()
    if re.search(r"\bUSD\b|US\$|D[ÓO]LAR", joined):
        return "US$"
    if re.search(r"\bSOLES?\b|\bPEN\b|S/?\.?", joined):
        return "S/."
    return None


def inferir_ramo_producto_mapfre(
    nombre_ramo: str | None = None,
    titulo_pdf: str | None = None,
    texto_pdf: str | None = None,
) -> tuple[str | None, str | None]:
    combined = _ascii(" ".join(v or "" for v in (titulo_pdf, texto_pdf, nombre_ramo)))

    if "TRABAJO DE RIESGO PENSION" in combined or "SCTR PENS" in combined:
        return "SCTR", "PENSION | SCTR - Pensiones"

    if "TRABAJO DE RIESGO SALUD" in combined or "SCTR SALUD" in combined:
        return "SCTR", "SALUD"

    if "FORMACION LABORAL" in combined:
        return "FORMACION LABORAL", "PLAN A"

    if "SALUD EPS" in combined or ("PLAN INDIVIDUAL" in combined and "SALUD" in combined):
        return "SALUD EPS", "PLAN INDIVIDUAL"

    # Vida Ley (VIDA EN GRUPO SEGUN D.L.688): el ramo es seguro, pero el
    # producto (EMPLEADOS / OBREROS / ambos) lo confirma el usuario.
    if re.search(r"\bVIDA\s*-?\s*LEY\b", combined) or re.search(r"\bD\.?\s*L\.?\s*N?[°O.]?\s*688\b", combined):
        return "VIDA - LEY", None

    return None, None


def _is_header(line: str) -> bool:
    value = _ascii(line)
    fragments = (
        "COMPANIA NRO", "POLIZA CLIENTE", "NRO REFERIDO",
        "NOMBRE RAMO", "NRO RECIBO", "ESTADO RECIBO",
        "FECHA MOVIMIENTO", "PRIMA NETA", "IMPORTE COMISION",
    )
    return sum(fragment in value for fragment in fragments) >= 2


def _logical_rows(text: str) -> list[str]:
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line and not _is_header(line)]
    rows, current = [], ""
    end_pattern = re.compile(
        r"\d{1,2}/\d{1,2}/\d{4}\s+"
        r"(?:S/?\.?|US\$|USD)?\s*-?[\d.,]+\s+"
        r"-?[\d.,]+\s*%?\s+"
        r"(?:S/?\.?|US\$|USD)?\s*-?[\d.,]+\s*$",
        re.I,
    )
    for line in lines:
        current = f"{current} {line}".strip()
        if end_pattern.search(current):
            rows.append(current)
            current = ""
    if current:
        rows.append(current)
    return rows


def _split_policy_and_client(token: str) -> tuple[str, str]:
    """Separa una póliza pegada al inicio del cliente."""
    raw = str(token or "").strip()
    compact = re.sub(r"[\s._-]+", "", raw.upper())
    match = re.match(r"[0-9OQDIL|ZASGB]+", compact)

    if not match:
        return "", raw

    consumed = min(len(match.group(0)), MAPFRE_POLICY_MAX_LENGTH)
    policy_raw = compact[:consumed]
    client_suffix = compact[consumed:]

    return normalizar_poliza_ocr(policy_raw), client_suffix


def _parse_row(row: str) -> MapfreRecord | None:
    company_match = re.search(r"\b(MAPFRE\s+(?:EPS|PERU|VIDA))\b", row, re.I)
    tail = re.search(
        r"(?P<fecha>\d{1,2}/\d{1,2}/\d{4})\s+"
        r"(?P<prima>(?:S/?\.?|US\$|USD)?\s*-?[\d.,]+)\s+"
        r"(?P<comision>-?[\d.,]+)\s*%?\s+"
        r"(?P<monto>(?:S/?\.?|US\$|USD)?\s*-?[\d.,]+)\s*$",
        row, re.I,
    )
    if not company_match or not tail:
        return None

    before_tail = row[:tail.start()].strip()
    after_company = before_tail[company_match.end():].strip()
    tokens = after_company.split()

    policy_idx = None
    policy = ""
    attached_client = ""

    for index, token in enumerate(tokens):
        candidate, suffix = _split_policy_and_client(token)
        if len(candidate) >= 6:
            policy_idx = index
            policy = candidate
            attached_client = suffix
            break

    if policy_idx is None:
        return None

    remainder_parts = []
    if attached_client:
        remainder_parts.append(attached_client)
    remainder_parts.extend(tokens[policy_idx + 1:])
    remainder = " ".join(remainder_parts)

    # El OCR MAPFRE puede unir el final de "Nombre Ramo" con el aviso:
    #   SEGURO DE S759755326
    # Por eso el aviso se detecta aunque no exista un espacio antes.
    aviso_matches = list(
        re.finditer(
            r"(?<!\d)(?P<aviso>\d{6,12})(?!\d)",
            remainder,
        )
    )
    if not aviso_matches:
        return None

    aviso_match = aviso_matches[-1]
    aviso_value = aviso_match.group("aviso")
    aviso_original, aviso_limpio = normalizar_aviso(aviso_value)

    middle = remainder[:aviso_match.start("aviso")].strip()
    after_notice = remainder[aviso_match.end("aviso"):].strip()

    ramo_keywords = (
        "SCTR SALUD", "SCTR PENSION", "SCTR PENSIO",
        "SEGURO DE S", "FORMACION LABORAL", "SALUD EPS",
    )
    ramo_start = None
    middle_ascii = _ascii(middle)

    for keyword in ramo_keywords:
        idx = middle_ascii.find(_ascii(keyword))
        if idx >= 0:
            ramo_start = idx
            break

    if ramo_start is None:
        cliente = middle or None
        nombre_ramo = None
    else:
        cliente = middle[:ramo_start].strip() or None
        nombre_ramo = middle[ramo_start:].strip() or None

    referred = None
    if after_notice:
        referred_match = re.search(r"\b\d+\b", after_notice)
        if referred_match:
            referred = referred_match.group()

    ramo, producto = inferir_ramo_producto_mapfre(nombre_ramo=nombre_ramo)
    compania = _ascii(company_match.group(1))
    moneda = detectar_moneda(tail.group("prima"), tail.group("monto"))

    return MapfreRecord(
        aviso_original=aviso_original,
        aviso_limpio=aviso_limpio,
        poliza_certf=policy,
        fecha_pago=tail.group("fecha"),
        prima_neta=convertir_float(tail.group("prima")),
        comision=convertir_float(tail.group("comision")),
        monto_comision=convertir_float(tail.group("monto")),
        compania=compania,
        cliente=cliente,
        numero_referido=referred,
        nombre_ramo=nombre_ramo,
        moneda=moneda,
        ramo=ramo,
        producto=producto,
    )




def _normalize_header(value: str) -> str:
    return re.sub(r"[^A-Z0-9%]+", " ", _ascii(value)).strip()


def _parse_tabular_rows(texto: str) -> list[MapfreRecord]:
    """Parsea tablas MAPFRE separadas por tabulaciones preservando celdas vacías.

    Este formato es preferente cuando el texto proviene de Excel, una tabla
    copiada desde la aseguradora o una herramienta externa. Al trabajar por
    columnas evita inferir los límites entre Cliente, Nro. Referido y Nombre
    Ramo a partir de espacios.
    """
    raw_lines = [line.rstrip("\r") for line in texto.splitlines() if line.strip()]
    if len(raw_lines) < 2 or "\t" not in raw_lines[0]:
        return []

    headers = raw_lines[0].split("\t")
    normalized_headers = [_normalize_header(h) for h in headers]

    aliases = {
        "COMPANIA": "compania",
        "NRO POLIZA": "poliza",
        "CLIENTE": "cliente",
        "NRO REFERIDO": "referido",
        "NOMBRE RAMO": "ramo",
        "NRO RECIBO": "aviso",
        "ESTADO RECIBO": "estado",
        "FECHA MOVIMIENTO": "fecha",
        "PRIMA NETA": "prima",
        "%COMISION": "comision",
        "% COMISION": "comision",
        "IMPORTE COMISION": "monto",
    }

    column_map: dict[str, int] = {}
    for idx, header in enumerate(normalized_headers):
        compact = header.replace(" ", "")
        for alias, field in aliases.items():
            if header == alias or compact == alias.replace(" ", ""):
                column_map[field] = idx
                break

    required_columns = {"compania", "poliza", "cliente", "ramo", "aviso", "fecha", "prima", "comision", "monto"}
    if not required_columns.issubset(column_map):
        return []

    records: list[MapfreRecord] = []
    for raw_line in raw_lines[1:]:
        if "\t" not in raw_line:
            continue
        cells = raw_line.split("\t")
        if len(cells) < len(headers):
            cells.extend([""] * (len(headers) - len(cells)))

        def cell(field: str) -> str:
            idx = column_map.get(field)
            return cells[idx].strip() if idx is not None and idx < len(cells) else ""

        company_value = cell("compania")
        company_match = re.search(r"MAPFRE\s+(?:EPS|PERU|VIDA)", company_value, re.I)
        if not company_match:
            continue

        policy = normalizar_poliza_ocr(cell("poliza"))
        if len(policy) < 6:
            continue

        try:
            aviso_original, aviso_limpio = normalizar_aviso(cell("aviso"))
            prima = convertir_float(cell("prima"))
            comision = convertir_float(cell("comision"))
            monto = convertir_float(cell("monto"))
        except (TypeError, ValueError):
            continue

        nombre_ramo = cell("ramo") or None
        ramo, producto = inferir_ramo_producto_mapfre(nombre_ramo=nombre_ramo)
        records.append(MapfreRecord(
            aviso_original=aviso_original,
            aviso_limpio=aviso_limpio,
            poliza_certf=policy,
            fecha_pago=cell("fecha"),
            prima_neta=prima,
            comision=comision,
            monto_comision=monto,
            compania=_ascii(company_match.group(0)),
            cliente=cell("cliente") or None,
            numero_referido=cell("referido") or None,
            nombre_ramo=nombre_ramo,
            estado_recibo=cell("estado") or None,
            moneda=detectar_moneda(cell("prima"), cell("monto")),
            ramo=ramo,
            producto=producto,
        ))

    return records

def _parse_key_value_blocks(texto: str) -> list[MapfreRecord]:
    """Acepta entradas MAPFRE en formato Campo: valor.

    Sirve como formato de contingencia para texto ordenado manualmente o por
    una herramienta externa, sin reemplazar el parser tabular existente.
    """
    labels = {
        "COMPANIA": "compania",
        "NRO. POLIZA": "poliza",
        "NRO POLIZA": "poliza",
        "CLIENTE": "cliente",
        "NRO. REFERIDO": "referido",
        "NRO REFERIDO": "referido",
        "NOMBRE RAMO": "ramo",
        "NRO. RECIBO": "aviso",
        "NRO RECIBO": "aviso",
        "ESTADO RECIBO": "estado",
        "FECHA MOVIMIENTO": "fecha",
        "PRIMA NETA": "prima",
        "%COMISION": "comision",
        "% COMISION": "comision",
        "IMPORTE COMISION": "monto",
    }

    blocks: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for raw_line in texto.splitlines():
        line = raw_line.strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        normalized_key = _ascii(key).replace("Ó", "O")
        field = labels.get(normalized_key)
        if not field:
            continue
        if field == "compania" and current:
            blocks.append(current)
            current = {}
        current[field] = value.strip()
    if current:
        blocks.append(current)

    records: list[MapfreRecord] = []
    for data in blocks:
        required = ("compania", "poliza", "aviso", "fecha", "prima", "comision", "monto")
        if not all(data.get(field) for field in required):
            continue
        company_match = re.search(r"MAPFRE\s+(?:EPS|PERU|VIDA)", data["compania"], re.I)
        if not company_match:
            continue
        policy = normalizar_poliza_ocr(data["poliza"])
        if len(policy) < 6:
            continue
        try:
            aviso_original, aviso_limpio = normalizar_aviso(data["aviso"])
            prima = convertir_float(data["prima"])
            comision = convertir_float(data["comision"])
            monto = convertir_float(data["monto"])
        except (TypeError, ValueError):
            continue

        nombre_ramo = data.get("ramo") or None
        ramo, producto = inferir_ramo_producto_mapfre(nombre_ramo=nombre_ramo)
        records.append(MapfreRecord(
            aviso_original=aviso_original,
            aviso_limpio=aviso_limpio,
            poliza_certf=policy,
            fecha_pago=data["fecha"].strip(),
            prima_neta=prima,
            comision=comision,
            monto_comision=monto,
            compania=_ascii(company_match.group(0)),
            cliente=data.get("cliente") or None,
            numero_referido=data.get("referido") or None,
            nombre_ramo=nombre_ramo,
            estado_recibo=data.get("estado") or None,
            moneda=detectar_moneda(data.get("prima"), data.get("monto")),
            ramo=ramo,
            producto=producto,
        ))
    return records

def extraer_registros_mapfre_desde_texto(texto: str) -> list[MapfreRecord]:
    tabular_records = _parse_tabular_rows(texto)
    if tabular_records:
        return tabular_records

    key_value_records = _parse_key_value_blocks(texto)
    if key_value_records:
        return key_value_records

    records = []
    for row in _logical_rows(texto):
        record = _parse_row(row)
        if record:
            records.append(record)
    return records


def extraer_registros_mapfre(
    path: str | Path = DEFAULT_MAPFRE_INPUT_PATH,
) -> list[MapfreRecord]:
    return extraer_registros_mapfre_desde_texto(
        Path(path).read_text(encoding="utf-8-sig")
    )
