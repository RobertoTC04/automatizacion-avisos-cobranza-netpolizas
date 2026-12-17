from __future__ import annotations

import re

from .input_source import Company
from .normalizer_registry import CompanyOCRNormalizerRegistry


_DATE_RE = re.compile(r"(?m)^\s*(\d{2}/\d{2}/\d{4})\b")


def build_default_ocr_normalizer_registry() -> CompanyOCRNormalizerRegistry:
    registry = CompanyOCRNormalizerRegistry()
    registry.register(Company.SANITAS, _normalize_sanitas)
    registry.register(Company.PROTECTA, _normalize_protecta)
    registry.register(Company.PACIFICO, _normalize_pacifico)
    registry.register(Company.RIMAC, _normalize_rimac)
    registry.register(Company.MAPFRE, _normalize_mapfre)
    registry.register(Company.LA_POSITIVA, _normalize_la_positiva)
    return registry


def normalize_company_ocr_text(company: Company, text: str) -> str:
    """Compatibilidad con el código actual."""
    return build_default_ocr_normalizer_registry().normalize(company, text)


def _normalize_sanitas(text: str) -> str:
    text = _basic_sanitas_cleanup(text)
    blocks = _split_date_blocks(text)
    normalized_records: list[str] = []

    for block in blocks:
        record = _build_sanitas_record(block)
        if record:
            normalized_records.append(record)

    # Si no pudo reconstruir nada, conserva el OCR limpio para diagnóstico.
    return "\n".join(normalized_records) if normalized_records else text


def _basic_sanitas_cleanup(text: str) -> str:
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[ \t]+", " ", value)

    # Variantes frecuentes de Sanitas/Proforma/F002, sin inventar números.
    value = re.sub(r"\bSant(?:a|i|l|u)s\b|\bSanltas\b|\bSanitus\b", "Sanitas", value, flags=re.I)
    value = re.sub(r"\b(?:Profomma|Profoome|Prororine|Profcoie|Profcrma|Protcuina)\b", "Proforma", value, flags=re.I)
    value = re.sub(r"\bF(?:oo|o0|0o|uu|00|0\?)2?\b", "F002", value, flags=re.I)
    value = re.sub(r"\((\d{1,3}[.,]\d{2})\s*9\)", r"(\1 %)", value)
    value = re.sub(r"\((\d{1,3}[.,]\d{2})\s*%\s*\)", r"(\1 %)", value)
    value = re.sub(r"\bRUC\s+(\d{11})\b", r"RUC - \1", value, flags=re.I)
    return value.strip()





_RIMAC_PRODUCTS = (
    "S.C.T.R. - PENS",
    "SCTR - PENS",
    "SCTR PENS",
    "S.C.T.R. PENS",
    "SALUD RED MÉDIC",
    "SALUD RED MEDIC",
    "SALUD FLEXIBLE",
    "VIDA LEY D.L. 688",
    "VIDA LEY DL 688",
    "VIDA LEY D.L. 6",
    "VIDALEYRE",
)


def _normalize_rimac(text: str) -> str:
    """Reconstruye filas Rímac partidas por el OCR usando su estructura."""
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in value.splitlines() if line.strip()]

    # Descarta solo encabezados reconocibles.
    content_lines = [
        line
        for line in lines
        if not _is_rimac_header(line)
    ]

    blocks = _split_rimac_product_blocks(content_lines)
    normalized: list[str] = []

    for block in blocks:
        row = _build_rimac_row(block)
        if row:
            normalized.append(row)

    return "\n".join(normalized) if normalized else value.strip()


def _is_rimac_header(line: str) -> bool:
    normalized = _normalize_ascii_upper(line)
    header_fragments = (
        "PRODUCTO POLIZA CLIENTE DOCUMENTO",
        "DOC.SUNAT",
        "DOC SUNAT",
        "FECHA PRIMA",
        "PORCENT",
        "COMISION",
        "PAGO TOTAL",
    )
    return any(fragment in normalized for fragment in header_fragments)


def _normalize_ascii_upper(value: str) -> str:
    import unicodedata

    normalized = unicodedata.normalize("NFKD", value)
    normalized = "".join(
        char for char in normalized
        if not unicodedata.combining(char)
    )
    return re.sub(r"\s+", " ", normalized).strip().upper()


def _detect_rimac_product(line: str) -> str | None:
    normalized_line = _normalize_ascii_upper(line)

    for product in sorted(_RIMAC_PRODUCTS, key=len, reverse=True):
        if normalized_line.startswith(_normalize_ascii_upper(product)):
            return product

    return None


def _split_rimac_product_blocks(lines: list[str]) -> list[list[str]]:
    blocks: list[list[str]] = []
    current: list[str] = []

    for line in lines:
        if _detect_rimac_product(line):
            if current:
                blocks.append(current)
            current = [line]
        elif current:
            current.append(line)

    if current:
        blocks.append(current)

    return blocks


def _build_rimac_row(block: list[str]) -> str | None:
    """Reconstruye una fila Rímac sin depender de casos particulares.

    La primera línea contiene normalmente producto, póliza, cliente, aviso,
    prefijo Sunat, tipo, fecha e importes. Las líneas siguientes pueden contener
    la continuación del cliente y el correlativo del documento Sunat.
    """
    if not block:
        return None

    first_line = block[0]

    # PaddleOCR puede pegar el aviso al final del cliente:
    # "CONSORCIO DEMOLQ-7562755919".
    # Separa de forma general cualquier LQ-/CC- precedido por una letra.
    first_line = re.sub(
        r"(?<=[A-Za-zÁÉÍÓÚÜÑáéíóúüñ])(?=(?:LQ|CC)-\d)",
        " ",
        first_line,
        flags=re.I,
    )

    product = _detect_rimac_product(first_line)
    if not product:
        return None

    aviso_match = re.search(
        r"\b((?:LQ|CC)\s*-?\s*\d+)\b",
        first_line,
        flags=re.I,
    )
    sunat_prefix_match = re.search(
        r"\b(?P<prefix>[A-Z]{1,3}-[A-Z0-9]+-)",
        first_line,
        flags=re.I,
    )
    tail_match = re.search(
        r"\b(?P<tipo>[A-Z]{2,8})\s+"
        r"(?P<fecha>\d{1,2}/\d{2}/\d{4})\s+"
        r"(?P<prima>-?[\d.,]+)\s+"
        r"(?P<comision>-?[\d.,]+)\s+"
        r"(?P<monto>-?[\d.,]+)\s*$",
        first_line,
        flags=re.I,
    )

    if not (aviso_match and sunat_prefix_match and tail_match):
        return None

    # Quita el producto del inicio sin depender de tildes o espaciado exacto.
    first_tokens = first_line.split()
    product_tokens = product.split()
    remainder = " ".join(first_tokens[len(product_tokens):]).strip()

    relative_aviso = re.search(
        r"\b((?:LQ|CC)\s*-?\s*\d+)\b",
        remainder,
        flags=re.I,
    )
    if not relative_aviso:
        return None

    before_aviso = remainder[:relative_aviso.start()].strip()
    before_tokens = before_aviso.split()

    policy_index = next(
        (
            index
            for index, token in enumerate(before_tokens)
            if re.fullmatch(r"(?:00P\d+|\d{7,})", token, flags=re.I)
        ),
        None,
    )
    if policy_index is None:
        return None

    policy = before_tokens[policy_index]
    client_first = " ".join(
        before_tokens[:policy_index] + before_tokens[policy_index + 1:]
    ).strip()

    continuation = " ".join(block[1:]).strip()
    document_candidates = re.findall(
        r"(?<!\d)(0\d{7,11})(?!\d)",
        continuation,
    )
    if not document_candidates:
        return None

    # En las continuaciones el correlativo Sunat es el último número largo.
    document_number = document_candidates[-1]
    client_continuation = re.sub(
        rf"(?<!\d){re.escape(document_number)}(?!\d)",
        " ",
        continuation,
        count=1,
    )
    client_continuation = re.sub(
        r"\s+",
        " ",
        client_continuation,
    ).strip(" -")

    client = " ".join(
        part
        for part in (client_first, client_continuation)
        if part
    )
    client = _dedupe_adjacent_rimac_client(
        re.sub(r"\s+", " ", client).strip()
    )

    fecha = _normalize_partial_date(tail_match.group("fecha"))

    return " ".join(
        [
            product,
            policy,
            client,
            aviso_match.group(1).replace(" ", "").upper(),
            f"{sunat_prefix_match.group('prefix').upper()}{document_number}",
            tail_match.group("tipo").upper(),
            fecha,
            tail_match.group("prima"),
            tail_match.group("comision"),
            tail_match.group("monto"),
        ]
    )


def _normalize_partial_date(value: str) -> str:
    day, month, year = value.split("/")
    return f"{day.zfill(2)}/{month}/{year}"


def _dedupe_adjacent_rimac_client(client: str) -> str:
    """Reduce repeticiones exactas adyacentes sin alterar nombres válidos."""
    tokens = client.split()

    # Busca secuencias repetidas contiguas de longitud 2..6.
    for size in range(min(6, len(tokens) // 2), 1, -1):
        index = 0
        output: list[str] = []

        while index < len(tokens):
            current = tokens[index:index + size]
            following = tokens[index + size:index + (2 * size)]

            if current and current == following:
                output.extend(current)
                index += 2 * size
            else:
                output.append(tokens[index])
                index += 1

        tokens = output

    return " ".join(tokens)


def _normalize_pacifico(text: str) -> str:
    """Limpieza OCR conservadora para tablas Pacífico."""
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[ \t]+", " ", value)

    # Corrige únicamente fracciones de documento donde OCR confunde cero con O.
    # Ejemplos: 0/o, O/0, o/o -> 0/0.
    value = re.sub(
        r"(?<!\w)[oO0]\s*/\s*[oO0](?!\w)",
        "0/0",
        value,
    )

    # Conserva signos negativos y separadores de importes.
    return value.strip()


def _normalize_protecta(text: str) -> str:
    text = _basic_protecta_cleanup(text)
    blocks = _split_date_blocks(text)
    normalized_records: list[str] = []

    for block in blocks:
        record = _build_protecta_record(block)
        if record:
            normalized_records.append(record)

    return "\n".join(normalized_records) if normalized_records else text


def _basic_protecta_cleanup(text: str) -> str:
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\bProtecta\s+S[.]?A[.]?\b", "Protecta S.A.", value, flags=re.I)
    value = re.sub(r"\bAC-SCTR\s*-?\s*(\d+)\b", r"AC-SCTR-\1", value, flags=re.I)
    value = re.sub(r"\((\d{1,3}[.,]\d{2})\s*9\)", r"(\1 %)", value)
    value = re.sub(r"\((\d{1,3}[.,]\d{2})\s*%\s*\)", r"(\1 %)", value)
    value = re.sub(r"\bRUC\s+(\d{11})\b", r"RUC - \1", value, flags=re.I)
    return value.strip()


def _build_protecta_record(block: str) -> str | None:
    date_match = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", block)
    aviso_match = re.search(r"\b((?:CC-)?AC-SCTR-?\d+(?:/\d+)?)\b", block, flags=re.I)
    ruc_match = re.search(r"\bRUC\s*-?\s*(\d{11})\b", block, flags=re.I)
    percent_match = re.search(r"\((\d{1,3}[.,]\d{2})\s*%\)", block)

    if not (date_match and aviso_match and ruc_match and percent_match):
        return None

    factura = _extract_factura_prefix(
        block,
        "F007",
        excluded_numbers={aviso_match.group(1), ruc_match.group(1)},
    )
    prima = _extract_prima(block, aviso_match.end(), ruc_match.start())
    cliente = _extract_cliente(block, ruc_match.end())

    if not (factura and prima and cliente):
        return None

    porcentaje = percent_match.group(1).replace(",", ".")
    return "\n".join(
        [
            date_match.group(1),
            "Aviso de cobranza - Protecta S.A.",
            aviso_match.group(1).upper(),
            factura,
            prima,
            "0.00",
            f"({porcentaje} %)",
            f"RUC - {ruc_match.group(1)} {cliente}",
        ]
    )


def _extract_factura_prefix(
    block: str,
    prefix: str,
    excluded_numbers: set[str] | None = None,
) -> str | None:
    escaped = re.escape(prefix)
    excluded_digits = {
        re.sub(r"\D", "", value)
        for value in (excluded_numbers or set())
        if value
    }

    # Caso ideal: prefijo y correlativo aparecen juntos.
    match = re.search(
        rf"\b{escaped}\s*[- ]?\s*(0\d{{7,9}})\b",
        block,
        flags=re.I,
    )
    if match and match.group(1) not in excluded_digits:
        return f"{prefix}-{match.group(1)}"

    if not re.search(rf"\b{escaped}\b", block, flags=re.I):
        return None

    # Cuando la celda está separada visualmente, descarta números que ya
    # pertenecen al aviso o al RUC. Así no depende de avisos concretos.
    candidates = re.findall(r"(?<!\d)(0\d{7,9})(?!\d)", block)
    valid_candidates = [
        candidate
        for candidate in candidates
        if candidate not in excluded_digits
    ]

    if not valid_candidates:
        return None

    return f"{prefix}-{valid_candidates[0]}"


def _split_date_blocks(text: str) -> list[str]:
    matches = list(_DATE_RE.finditer(text))
    blocks: list[str] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        block = text[match.start():end].strip()
        if block:
            blocks.append(block)
    return blocks


def _build_sanitas_record(block: str) -> str | None:
    date_match = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", block)
    aviso_match = re.search(r"\b((?:CC-)?PF-SCTR-?\d+(?:/\d+)?)\b", block, flags=re.I)
    ruc_match = re.search(r"\bRUC\s*-?\s*(\d{11})\b", block, flags=re.I)
    percent_match = re.search(r"\((\d{1,3}[.,]\d{2})\s*%\)", block)

    if not (date_match and aviso_match and ruc_match and percent_match):
        return None

    factura = _extract_factura(block)
    prima = _extract_prima(block, aviso_match.end(), ruc_match.start())
    cliente = _extract_cliente(block, ruc_match.end())

    if not (factura and prima and cliente):
        return None

    porcentaje = percent_match.group(1).replace(",", ".")
    return "\n".join(
        [
            date_match.group(1),
            "Proforma - Sanitas Perú S.A.",
            aviso_match.group(1).upper(),
            factura,
            prima,
            "0.00",  # El extractor no usa monto comisión, solo exige la posición.
            f"({porcentaje} %)",
            f"RUC - {ruc_match.group(1)} {cliente}",
        ]
    )


def _extract_factura(block: str) -> str | None:
    # Caso ideal: F002 y correlativo juntos.
    match = re.search(r"\bF\s*0{2}2\s*[- ]?\s*(0\d{6,9})\b", block, flags=re.I)
    if match:
        return f"F002-{match.group(1)}"

    # OCR puede separar el correlativo y ubicarlo antes/después de F002.
    if re.search(r"\bF\s*0{2}2\b", block, flags=re.I):
        candidates = re.findall(r"(?<!\d)(0\d{7})(?!\d)", block)
        if candidates:
            return f"F002-{candidates[0]}"
    return None


def _extract_prima(block: str, start: int, end: int) -> str | None:
    segment = block[start:end]
    # Excluye porcentajes y toma el primer importe decimal entre aviso y RUC.
    segment = re.sub(r"\([^)]*%[^)]*\)", " ", segment)
    amounts = re.findall(r"(?<!\d)(\d{1,6}[.,]\d{2})(?!\d)", segment)
    if not amounts:
        return None
    return amounts[0].replace(",", ".")


def _extract_cliente(block: str, start: int) -> str | None:
    remainder = block[start:].lstrip(" -")
    first_line = remainder.splitlines()[0] if remainder else ""
    client = " ".join(first_line.split())

    # Limpieza visual puntual; preserva PERU cuando forma parte del cliente.
    client = re.sub(r"\bS\s*\.?\s*A\s*\.?\b", "", client, flags=re.I)
    client = re.sub(r"\bE[.]?lRL\b", "EIRL", client, flags=re.I)
    client = re.sub(r"\bELRL\b", "EIRL", client, flags=re.I)
    client = re.sub(r"\s+", " ", client).strip(" -.,")
    return client or None

def _normalize_mapfre(text: str) -> str:
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(
        r"\bMAPFRE\s+PER[ÚU]\b",
        "MAPFRE PERU",
        value,
        flags=re.I,
    )
    return value.strip()

def _normalize_la_positiva(text: str) -> str:
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in value.splitlines() if line.strip()]
    return "\n".join(lines)
