from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from datetime import datetime

from app.extractors.mapfre_text_extractor import convertir_float
from app.core.currency import detectar_moneda_pdf
from app.core.pdf_text_cache import extract_pdf_text
from app.models.mapfre_pdf_data import MapfrePdfData


DATE_RE = r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
TEXT_DATE_RE = r"\d{1,2}[-/]?[A-ZÁÉÍÓÚÑ]{3,9}[-/]?\d{2,4}"
ANY_DATE_RE = rf"(?:{DATE_RE}|{TEXT_DATE_RE})"

_MONTHS = {
    "ENE": 1, "ENERO": 1, "JAN": 1, "JANUARY": 1,
    "FEB": 2, "FEBRERO": 2, "FEBRUARY": 2,
    "MAR": 3, "MARZO": 3, "MARCH": 3,
    "ABR": 4, "ABRIL": 4, "APR": 4, "APRIL": 4,
    "MAY": 5, "MAYO": 5,
    "JUN": 6, "JUNIO": 6, "JUNE": 6,
    "JUL": 7, "JULIO": 7, "JULY": 7,
    "AGO": 8, "AGOSTO": 8, "AUG": 8, "AUGUST": 8,
    "SEP": 9, "SET": 9, "SEPT": 9, "SEPTIEMBRE": 9, "SEPTEMBER": 9,
    "OCT": 10, "OCTUBRE": 10, "OCTOBER": 10,
    "NOV": 11, "NOVIEMBRE": 11, "NOVEMBER": 11,
    "DIC": 12, "DICIEMBRE": 12, "DEC": 12, "DECEMBER": 12,
}


def extraer_texto_pdf_mapfre(path: str | Path) -> str:
    text = extract_pdf_text(path, mode="plain").strip()
    if not text:
        raise ValueError(f"No se pudo extraer texto del PDF MAPFRE: {path}")
    return text


def _ascii(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(char for char in value if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", value).strip().upper()


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _find_first(patterns: list[str], text: str) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I | re.S)
        if match:
            return re.sub(r"\s+", " ", match.group(1)).strip()
    return None


def _normalize_date(value: str | None) -> str | None:
    if not value:
        return None

    raw = re.sub(r"\s+", "", value).strip().upper()
    numeric = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})", raw)
    if numeric:
        day, month, year = map(int, numeric.groups())
        if year < 100:
            year += 2000
        try:
            return datetime(year, month, day).strftime("%d/%m/%Y")
        except ValueError:
            return None

    textual = re.fullmatch(
        r"(\d{1,2})[-/]?([A-ZÁÉÍÓÚÑ]{3,9})[-/]?(\d{2,4})",
        raw,
    )
    if textual:
        day = int(textual.group(1))
        month_name = _ascii(textual.group(2))
        month = _MONTHS.get(month_name)
        year = int(textual.group(3))
        if year < 100:
            year += 2000
        if month:
            try:
                return datetime(year, month, day).strftime("%d/%m/%Y")
            except ValueError:
                return None

    return None


def _date_tokens(value: str) -> list[str]:
    return [
        normalized
        for token in re.findall(ANY_DATE_RE, value, flags=re.I)
        if (normalized := _normalize_date(token))
    ]


def _normalize_currency(text: str) -> str | None:
    return detectar_moneda_pdf(text)


def _extract_policy_and_notice(
    text: str,
    aviso_hint: str,
    poliza_hint: str | None,
) -> tuple[str, str]:
    aviso_digits = _digits(aviso_hint)
    if not aviso_digits:
        raise ValueError("El aviso MAPFRE está vacío")

    # Formato real:
    # NÚMERO DE PÓLIZA : 5044200036661 759961084
    combined = re.search(
        r"N[ÚU]MERO\s+DE\s+P[ÓO]LIZA\s*:?\s*"
        r"(?P<poliza>\d{8,})\s+(?P<aviso>\d{6,})",
        text,
        flags=re.I,
    )
    if combined and _digits(combined.group("aviso")) == aviso_digits:
        return _digits(combined.group("poliza")), aviso_digits

    policy = _find_first(
        [
            r"P[ÓO]LIZA\s*N[º°]?\s*:?\s*(\d{8,})",
            r"N[ÚU]MERO\s+DE\s+P[ÓO]LIZA\s*:?\s*(\d{8,})",
            r"P[ÓO]LIZA\s+(?:COLECTIVO\s+\d+\s+)?(\d{8,})",
            r"\bP[ÓO]LIZA\s*:?\s*(\d{8,})",
            r"(?m)^\s*(\d{10,15})\s+(?:CAMPA[NÑ]A|SUPLEMENTO|COLECTIVO)\b",
        ],
        text,
    )
    policy_digits = _digits(policy or poliza_hint)

    if not policy_digits:
        raise ValueError("No se pudo extraer una póliza MAPFRE válida")

    return policy_digits, aviso_digits


def _extract_notice_candidates(text: str) -> set[str]:
    candidates: set[str] = set()

    patterns = [
        r"\bRECIBO\s*:?\s*(\d{6,})",
        r"\bNRO\.?\s*RECIBO\s*:?\s*(\d{6,})",
        r"\bN[ÚU]MERO\s+DE\s+P[ÓO]LIZA\s*:?\s*\d{8,}\s+(\d{6,})",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.I):
            value = _digits(match.group(1))
            if value:
                candidates.add(value)

    # En algunos documentos el aviso solo aparece como número dentro de la línea
    # principal. Se conserva como respaldo, pero la selección siempre compara
    # contra el aviso exacto buscado.
    return candidates


def pdf_contiene_aviso_mapfre(
    path: str | Path,
    aviso: str,
    *,
    texto: str | None = None,
) -> bool:
    expected = _digits(aviso)
    if not expected:
        return False

    content = texto if texto is not None else extraer_texto_pdf_mapfre(path)
    candidates = _extract_notice_candidates(content)

    if expected in candidates:
        return True

    # Respaldo exacto por límites numéricos. Evita aceptar coincidencias parciales.
    return re.search(
        rf"(?<!\d){re.escape(expected)}(?!\d)",
        content,
    ) is not None


def _extract_client_and_document(text: str) -> tuple[str | None, str | None]:
    """Extrae cliente y documento en plantillas MAPFRE tabulares o verticales."""

    # Factura electrónica MAPFRE. En el orden interno del PDF, CONTRATANTE y
    # DIRECCIÓN pueden aparecer antes del valor, y el documento en otra columna.
    invoice_document = _find_first(
        [r"NRO\.?\s+DE\s+DOCUMENTO\s*:?\s*(\d{8,11})"],
        text,
    )
    # Factura F052: "CONTRATANTE / DIRECCIÓN" y debajo, en su propia línea, el
    # nombre; la dirección va en la línea siguiente.
    linea_cliente = re.search(
        r"CONTRATANTE[ \t]*\r?\n[ \t]*DIRECCI[ÓO]N[ \t]*\r?\n[ \t]*([^\r\n]+)", text, flags=re.I
    )
    invoice_client = (linea_cliente.group(1).strip() if linea_cliente else None) or _find_first(
        [
            r"CONTRATANTE\s+DIRECCI[ÓO]N\s+(.+?)"
            r"(?=\s+(?:CALLE|AV(?:DA)?\.?|JR\.?|JIR[ÓO]N|MZA\.?|FECHA\s+DE\s+EMISI[ÓO]N))",
            r"CONTRATANTE\s*:?\s*(.+?)\s+DIRECCI[ÓO]N\s*:?",
        ],
        text,
    )
    if invoice_client and invoice_document:
        cliente = re.sub(r"\s+", " ", invoice_client).strip(" -:")
        return cliente, _digits(invoice_document)

    # DATOS DEL CONTRATANTE / NOMBRE RUC. Tolera celdas pegadas por pypdf.
    contractor = re.search(
        r"DATOS\s*DEL\s*CONTRATANTE\s*"
        r"(?:NOMBRE\s*RUC\s*)?"
        r"(?P<cliente>.*?)"
        r"(?P<ruc>\d{8,11})"
        r"(?=\s*DIRECCI[ÓO]N)",
        text,
        flags=re.I | re.S,
    )
    if contractor:
        cliente = re.sub(r"\s+", " ", contractor.group("cliente")).strip(" -:")
        cliente = re.sub(r"^NOMBRE\s*RUC", "", cliente, flags=re.I).strip(" -:")
        if cliente:
            return cliente, _digits(contractor.group("ruc"))

    # Formato SCTR vertical.
    sctr = re.search(
        r"Contratante\s*:\s*"
        r"(?:RUC\s*:\s*)?"
        r"(?:Direcci[óo]n\s+Principal.*?\n)?"
        r"(?:Actividad.*?\n)?"
        r"(?:Colectivo\s+Asegurado.*?\n)?"
        r"(?P<cliente>[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ .,'&/-]{4,})\s*\n"
        r"(?P<ruc>\d{8,11})",
        text,
        flags=re.I | re.S,
    )
    if sctr:
        cliente = re.sub(r"\s+", " ", sctr.group("cliente")).strip()
        return cliente, _digits(sctr.group("ruc"))

    # Formularios verticales donde pypdf lista primero las etiquetas y luego
    # los valores: póliza/recibo, contratante y RUC quedan en líneas sucesivas.
    vertical = re.search(
        r"(?m)^\s*\d{8,15}\s+\d{6,12}\s*$\n"
        r"(?P<cliente>[^\n]{3,180})\n"
        r"(?P<ruc>\d{8,11})\s*$",
        text,
        flags=re.I,
    )
    if vertical:
        cliente = re.sub(r"\s+", " ", vertical.group("cliente")).strip(" -:")
        return cliente, _digits(vertical.group("ruc"))

    # Suplementos.
    supplement = re.search(
        r"Raz[óo]n\s+social\s+"
        r"(?P<cliente>.+?)\s+RUC\s+(?P<ruc>\d{8,11})",
        text,
        flags=re.I,
    )
    if supplement:
        cliente = re.sub(r"\s+", " ", supplement.group("cliente")).strip()
        return cliente, _digits(supplement.group("ruc"))

    # Carta de cobranza.
    letter = re.search(
        r"Se[ñn]or.*?:\s*(?P<cliente>.{3,160}?)\s+RUC\s*:?\s*(?P<ruc>\d{8,11})",
        text,
        flags=re.I | re.S,
    )
    if letter:
        cliente = re.sub(r"\s+", " ", letter.group("cliente")).strip()
        return cliente, _digits(letter.group("ruc"))

    return None, None


def _extract_company(text: str, company_hint: str | None) -> str | None:
    # "MAPFRE VIDA LEY" es el nombre del producto, no la compañía MAPFRE VIDA.
    normalized = re.sub(r"MAPFRE\s+VIDA\s+LEY", " ", _ascii(text))

    if "MAPFRE EPS" in normalized:
        return "MAPFRE EPS"
    if "MAPFRE VIDA" in normalized:
        return "MAPFRE VIDA"
    if "MAPFRE PERU" in normalized or "GRUPO MAPFRE PERU" in normalized:
        return "MAPFRE PERU"

    return company_hint


def _es_vida_ley(normalized: str) -> bool:
    """Vida Ley: "MAPFRE VIDA LEY", "VIDA EN GRUPO SEGUN D.L.688", "DL 688"..."""
    return bool(
        re.search(r"\bVIDA\s*-?\s*LEY\b", normalized)
        or re.search(r"\bD\.?\s*L\.?\s*N?[°O.]?\s*688\b", normalized)
    )


def _extract_ramo_producto(
    text: str,
    nombre_ramo_hint: str | None,
) -> tuple[str | None, str | None, str | None]:
    normalized = _ascii(text)

    if "SEGURO COMPLEMENTARIO DE TRABAJO DE RIESGO SALUD" in normalized:
        return (
            "SCTR",
            "SALUD",
            "SEGURO COMPLEMENTARIO DE TRABAJO DE RIESGO SALUD",
        )

    if (
        "SEGURO COMPLEMENTARIO DE TRABAJO DE RIESGO PENSIONES" in normalized
        or "SCTR PENSIONES" in normalized
    ):
        return (
            "SCTR",
            "PENSION | SCTR - Pensiones",
            "SEGURO COMPLEMENTARIO DE TRABAJO DE RIESGO PENSIONES",
        )

    # El suplemento real dice SUPLEMENTO DE SALUD, pero dentro de DATOS DEL
    # PRODUCTO confirma FORMACION LABORAL y PLAN A.
    if re.search(r"PRODUCTO\s+\d*\s*-\s*FORMACION\s+LABORAL", normalized):
        product = "PLAN A" if "PLAN A" in normalized else None
        return "FORMACION LABORAL", product or "PLAN A", "SUPLEMENTO DE SALUD"

    if "FORMACION LABORAL" in normalized:
        return "FORMACION LABORAL", "PLAN A", "SUPLEMENTO DE SALUD"

    if "SALUD EPS" in normalized or "PLAN INDIVIDUAL" in normalized:
        return "SALUD EPS", "PLAN INDIVIDUAL", "SALUD EPS"

    if _es_vida_ley(normalized):
        if "EMPLEADOS / OBREROS" in normalized or "EMPLEADOS Y OBREROS" in normalized:
            product = "EMPLEADOS / OBREROS"
        elif "OBREROS" in normalized and "EMPLEADOS" not in normalized:
            product = "OBREROS"
        elif "EMPLEADOS" in normalized:
            product = "EMPLEADOS"
        else:
            product = None
        return "VIDA - LEY", product, "VIDA EN GRUPO D.L.688"

    if "POLIZA DE SEGURO DE RESPONSABILIDAD CIVIL" in normalized:
        return (
            "RESPONSABILIDAD CIVIL",
            None,
            "POLIZA DE SEGURO DE RESPONSABILIDAD CIVIL",
        )

    hint = _ascii(nombre_ramo_hint)
    if _es_vida_ley(hint):
        return "VIDA - LEY", None, nombre_ramo_hint
    if "SCTR SALUD" in hint:
        return "SCTR", "SALUD", nombre_ramo_hint
    if "SCTR PENS" in hint:
        return "SCTR", "PENSION | SCTR - Pensiones", nombre_ramo_hint

    return None, None, None



def _normalize_long_date(value: str | None) -> str | None:
    """Normaliza fechas textuales tipo ``23 de Junio del 2026``.

    No depende de una ciudad o distrito concreto; solo interpreta la fecha.
    """
    if not value:
        return None

    match = re.search(
        r"(?P<day>\d{1,2})\s+DE\s+"
        r"(?P<month>[A-ZÁÉÍÓÚÑ]{3,12})\s+(?:DEL?|DE)\s+"
        r"(?P<year>\d{4})",
        value,
        flags=re.I,
    )
    if not match:
        return None

    month = _MONTHS.get(_ascii(match.group("month")))
    if not month:
        return None

    try:
        return datetime(
            int(match.group("year")),
            month,
            int(match.group("day")),
        ).strftime("%d/%m/%Y")
    except ValueError:
        return None


def _extract_document_date_fallback(
    text: str,
    *,
    vigencia_inicio: str | None,
    vigencia_fin: str | None,
) -> str | None:
    """Obtiene una fecha documental MAPFRE sin depender del nombre del lugar.

    Se usa únicamente cuando no existe una etiqueta explícita de fecha de
    emisión. Prioriza encabezados del tipo ``<localidad>, 23 de Junio del 2026``
    y, como respaldo, fechas numéricas aisladas en zonas documentales. Evita
    confundir vigencias, vencimientos, fechas de nacimiento o pagos.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return None

    excluded_same_line = re.compile(
        r"\b(?:VIGENCIA|VENCIMIENTO|NACIMIENTO|OBLIGACI[ÓO]N\s+DE\s+PAGO|"
        r"FECHA\s+DE\s+PAGO|NRO\.?\s*RECIBO|RECIBO|DESDE|HASTA)\b",
        flags=re.I,
    )
    positive_context = re.compile(
        r"\b(?:MAPFRE|P[ÓO]LIZA|CARTA|CONDICIONES\s+PARTICULARES|"
        r"CAPITAL\s+SOCIAL|C[ÓO]DIGO\s+SBS|SUPLEMENTO|RENOVACI[ÓO]N)\b",
        flags=re.I,
    )
    negative_context = re.compile(
        r"\b(?:VIGENCIA|VENCIMIENTO|NACIMIENTO|OBLIGACI[ÓO]N\s+DE\s+PAGO|"
        r"CRONOGRAMA\s+DE\s+PAGO|FECHA\s+DE\s+PAGO|RECIBO)\b",
        flags=re.I,
    )

    candidates: list[tuple[int, int, str]] = []
    forbidden_dates = {value for value in (vigencia_inicio, vigencia_fin) if value}

    long_date_re = re.compile(
        r"(?P<prefix>.*?)(?P<date>\d{1,2}\s+DE\s+"
        r"[A-ZÁÉÍÓÚÑ]{3,12}\s+(?:DEL?|DE)\s+\d{4})",
        flags=re.I,
    )

    for idx, line in enumerate(lines):
        # Caso más confiable: fecha textual en encabezado. El texto previo puede
        # ser cualquier localidad/sede, no una lista hardcodeada de distritos.
        long_match = long_date_re.search(line)
        if long_match and not excluded_same_line.search(line):
            normalized = _normalize_long_date(long_match.group("date"))
            if normalized and normalized not in forbidden_dates:
                prefix = long_match.group("prefix").strip(" ,:-")
                # Si existe prefijo, debe parecer texto humano (localidad/sede),
                # no una etiqueta funcional como VIGENCIA o VENCIMIENTO.
                has_text_prefix = bool(re.search(r"[A-ZÁÉÍÓÚÑa-záéíóúñ]", prefix))
                score = 105 if has_text_prefix else 82
                candidates.append((score, idx, normalized))

        # Respaldo general para formatos donde MAPFRE deja una fecha numérica
        # sola en el encabezado (pypdf puede separar la etiqueta del valor).
        numeric = re.fullmatch(rf"\s*({DATE_RE})\s*", line)
        if numeric:
            normalized = _normalize_date(numeric.group(1))
            if not normalized or normalized in forbidden_dates:
                continue

            positive_nearby = " ".join(
                lines[max(0, idx - 4): min(len(lines), idx + 5)]
            )
            negative_nearby = " ".join(
                lines[max(0, idx - 1): min(len(lines), idx + 2)]
            )
            score = 42
            if positive_context.search(positive_nearby):
                score += 28
            if negative_context.search(negative_nearby):
                score -= 55
            # Las fechas documentales suelen aparecer temprano; esto solo suma
            # confianza y nunca es una condición rígida.
            if idx < 80:
                score += 10
            candidates.append((score, idx, normalized))

    if not candidates:
        return None

    # Mayor confianza primero; ante empate, la primera aparición del documento.
    score, _idx, value = max(candidates, key=lambda item: (item[0], -item[1]))
    return value if score >= 60 else None


def _extract_dates(text: str) -> tuple[str | None, str | None, str | None]:
    """Extrae emisión y vigencia por contexto, tolerando fechas numéricas y textuales.

    Soporta facturas, pólizas y suplementos donde pypdf reordena columnas. No
    asume posiciones absolutas: busca marcadores semánticos y toma fechas dentro
    de ventanas pequeñas, evitando mezclar emisión con vigencia.
    """

    emission = None
    start = None
    end = None

    # Emisión: la fecha puede quedar inmediatamente después de la etiqueta o
    # varias líneas más abajo por el orden interno de las columnas.
    emission_markers = list(re.finditer(
        r"(?:FECHA\s+(?:DE\s+)?EMISI[ÓO]N|F\.?\s*EMISI[ÓO]N)",
        text,
        flags=re.I,
    ))
    for marker in emission_markers:
        block = text[marker.end():marker.end() + 260]
        dates = _date_tokens(block)
        if dates:
            emission = dates[0]
            break

    # Vigencia tabular: DESDE/HASTA puede aparecer junto o separado del título.
    vigencia_markers = list(re.finditer(
        r"VIGENCIA(?:\s+DESDE\s+HASTA)?",
        text,
        flags=re.I,
    ))
    for marker in vigencia_markers:
        block = text[marker.end():marker.end() + 420]
        dates = _date_tokens(block)
        if len(dates) >= 2:
            start, end = dates[0], dates[1]
            break

    # Patrones explícitos de respaldo.
    if not start:
        start = _normalize_date(_find_first(
            [
                rf"Inicio\s+de\s+Vigencia\s*:?\s*({ANY_DATE_RE})",
                rf"VIGENCIA\s+DESDE\s*:?\s*({ANY_DATE_RE})",
                rf"Desde\s*:?\s*({ANY_DATE_RE})",
            ],
            text,
        ))
    if not end:
        end = _normalize_date(_find_first(
            [
                rf"Vencimiento\s*:?\s*({ANY_DATE_RE})",
                rf"VIGENCIA\s+HASTA\s*:?\s*({ANY_DATE_RE})",
                rf"Hasta\s*:?\s*({ANY_DATE_RE})",
            ],
            text,
        ))
    if not emission:
        emission = _normalize_date(_find_first(
            [
                rf"F\.?\s*EMISI[ÓO]N\s*:?\s*({ANY_DATE_RE})",
                rf"Fecha\s+(?:de\s+)?Emisi[óo]n\s*:?\s*({ANY_DATE_RE})",
            ],
            text,
        ))

    # Fallback documental escalable: no depende de Miraflores, Lima ni de
    # ninguna localidad fija. Solo se activa si la extracción semántica anterior
    # no encontró emisión y usa contexto para evitar fechas de vigencia/pago.
    if not emission:
        emission = _extract_document_date_fallback(
            text,
            vigencia_inicio=start,
            vigencia_fin=end,
        )

    # Resumen narrativo.
    if not (start and end):
        summary = re.search(
            rf"\bInicia\s+el\s+(?P<inicio>{ANY_DATE_RE}).{{0,180}}?"
            rf"\bfinaliza\s+el\s+(?P<fin>{ANY_DATE_RE})",
            text,
            flags=re.I | re.S,
        )
        if summary:
            start = start or _normalize_date(summary.group("inicio"))
            end = end or _normalize_date(summary.group("fin"))

    # Respaldo para formularios verticales: pypdf puede extraer primero todas
    # las etiquetas y después sus valores. Se usa solo cuando existen los
    # marcadores semánticos de vigencia/emisión y faltan datos.
    if not (start and end and emission):
        normalized = _ascii(text)
        has_vertical_headers = (
            "INICIO DE VIGENCIA" in normalized
            and "FECHA DE EMISION" in normalized
            and "MONEDA" in normalized
        )
        if has_vertical_headers:
            # En este layout, el título IMPORTES puede formar parte del bloque
            # de etiquetas antes de que pypdf entregue los valores. Por eso se
            # toma una ventana inicial amplia, no se corta por ese encabezado.
            block = text[:2600]
            dates = _date_tokens(block)

            # Primer par válido = vigencia principal. En documentos con
            # vigencia de aplicación el mismo par puede repetirse.
            if (not start or not end) and len(dates) >= 2:
                start = start or dates[0]
                end = end or dates[1]

            if not emission:
                has_application = "INICIO DE VIGENCIA APLICACION" in normalized
                if has_application and len(dates) >= 5:
                    emission = dates[4]
                elif len(dates) >= 3:
                    emission = dates[2]

    return start, end, emission

def _extract_premiums(text: str) -> tuple[float | None, float | None]:
    """Extrae importes solo cuando etiqueta y monto están en la misma línea.

    MAPFRE puede fragmentar tablas como:
        Prima Comercial
        Prima Comercial + 118
        100

    Por eso no se permite que la expresión atraviese saltos de línea.
    La prima neta de la imagen/OCR sigue siendo la fuente principal.
    """

    money = r"(?:S/?\.?|US\$|USD)?[ \t]*-?[\d.,]+"

    net_patterns = [
        rf"(?im)^[ \t]*Prima[ \t]+Comercial"
        rf"(?![ \t]*\+)[ \t]*:?[ \t]*({money})[ \t]*$",
        rf"(?im)^[ \t]*Prima[ \t]+Neta"
        rf"[ \t]*:?[ \t]*({money})[ \t]*$",
    ]
    total_patterns = [
        rf"(?im)^[ \t]*Prima[ \t]+Comercial[ \t]*\+"
        rf"[ \t]*I\.?G\.?V\.?[ \t]*:?[ \t]*({money})[ \t]*$",
        rf"(?im)^[ \t]*Prima[ \t]+Total"
        rf"[ \t]*:?[ \t]*({money})[ \t]*$",
        rf"(?im)^[ \t]*Total[ \t]+a[ \t]+Pagar"
        rf"[ \t]*:?[ \t]*({money})[ \t]*$",
    ]

    net = None
    total = None

    for pattern in net_patterns:
        match = re.search(pattern, text)
        if match:
            net = match.group(1).strip()
            break

    for pattern in total_patterns:
        match = re.search(pattern, text)
        if match:
            total = match.group(1).strip()
            break

    return (
        convertir_float(net) if net else None,
        convertir_float(total) if total else None,
    )


def extraer_datos_pdf_mapfre(
    path: str | Path,
    *,
    aviso_hint: str,
    poliza_hint: str | None = None,
    compania_hint: str | None = None,
    nombre_ramo_hint: str | None = None,
) -> MapfrePdfData:
    text = extraer_texto_pdf_mapfre(path)

    if not pdf_contiene_aviso_mapfre(path, aviso_hint, texto=text):
        raise ValueError(
            f"El PDF no contiene el aviso exacto {aviso_hint}"
        )

    if not poliza_hint:
        # Sin liquidación (entrada "PDF de avisos"): en la factura F052 la póliza
        # solo queda junto a su etiqueta en el texto por columnas ("PÓLIZA :5074800080343").
        try:
            poliza_hint = _find_first(
                [r"P.LIZA\s*:\s*(\d{8,})"], extract_pdf_text(path, mode="layout")
            )
        except Exception:
            poliza_hint = None

    poliza, aviso = _extract_policy_and_notice(
        text,
        aviso_hint=aviso_hint,
        poliza_hint=poliza_hint,
    )
    cliente, ruc = _extract_client_and_document(text)
    ramo, producto, titulo = _extract_ramo_producto(
        text,
        nombre_ramo_hint=nombre_ramo_hint,
    )
    start, end, emission = _extract_dates(text)
    prima_neta, prima_total = _extract_premiums(text)

    # Recibo MAPFRE (ej. Vida Ley): en texto plano las columnas salen mezcladas
    # y la vigencia/prima se cruzan. En texto por columnas cada etiqueta queda
    # con su valor: "Inicio de Vigencia : 21/10/2026   Vencimiento :21/10/2027".
    try:
        layout = extract_pdf_text(path, mode="layout")
    except Exception:
        layout = ""
    if prima_neta is None:
        # Factura electrónica (ej. F052): valor sin IGV = OP. GRAVADA.
        gravada = _find_first([r"OP\.?\s*GRAVADA\s*(?:S/\.?|US\$|USD)?\s*(\d[\d,]*\.\d{2})"], text)
        total = _find_first([r"IMPORTE\s+TOTAL\s*(?:S/\.?|US\$|USD)?\s*(\d[\d,]*\.\d{2})"], text)
        if gravada and convertir_float(gravada):
            prima_neta = convertir_float(gravada)
            prima_total = prima_total if prima_total is not None else (convertir_float(total) if total else None)

    if layout:
        inicio_layout = _normalize_date(_find_first(
            [rf"Inicio\s+de\s+Vigencia\s*:\s*({ANY_DATE_RE})"], layout
        ))
        fin_layout = _normalize_date(_find_first(
            [rf"Vencimiento\s*:\s*({ANY_DATE_RE})"], layout
        ))
        if inicio_layout and fin_layout:
            start, end = inicio_layout, fin_layout
        if prima_neta is None or prima_total is None:
            neta_layout, total_layout = _extract_premiums(layout)
            prima_neta = prima_neta if prima_neta is not None else neta_layout
            prima_total = prima_total if prima_total is not None else total_layout

    return MapfrePdfData(
        aviso_original=aviso_hint,
        aviso_limpio=aviso,
        poliza_certf=poliza,
        fecha_emision=emission,
        vigencia_inicio=start,
        vigencia_fin=end,
        compania=_extract_company(text, compania_hint),
        cliente=cliente,
        ruc=ruc,
        ramo=ramo,
        producto=producto,
        titulo=titulo,
        prima_neta=prima_neta,
        prima_total=prima_total,
        moneda=_normalize_currency(text),
    )
