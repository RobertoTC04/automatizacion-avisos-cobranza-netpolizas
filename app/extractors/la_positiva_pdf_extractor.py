from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from pathlib import Path

from app.core.reference_code import contiene_referencia_exacta
from app.core.pdf_text_cache import extract_pdf_text
from app.models.la_positiva import LaPositivaRecord
from app.models.la_positiva_pdf_data import LaPositivaPdfData


_LA_POSITIVA_RUC = "20100210909"


def _text(path: Path) -> str:
    return extract_pdf_text(path, mode="plain")


def _norm(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip().upper()


def _date(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%d/%m/%Y")
        except ValueError:
            pass
    return None


def _first(patterns: list[str], text: str, flags: int = re.I | re.S) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags)
        if match:
            return match.group(1).strip()
    return None


def _currency_symbol(value: str | None) -> str | None:
    normalized = _norm(value or "")
    if not normalized:
        return None
    if re.search(r"\b(?:DOLARES?|USD)\b", normalized) or "US$" in normalized or "US $" in normalized:
        return "US$"
    if re.search(r"\b(?:SOLES?|PEN)\b", normalized) or re.search(r"S\s*/\.?", value or "", re.I):
        return "S/."
    return None


def _currency(text: str) -> str | None:
    """Obtiene la moneda desde campos semánticos de la póliza.

    No se cuentan símbolos en todo el documento: las cláusulas de La Positiva
    mencionan importes en US$ aun cuando la póliza real esté emitida en soles.
    """
    # 1) Campo explícito MONEDA de Condiciones Particulares.
    explicit = _first([
        r"\bMONEDA\s*:\s*([^\n]{1,30})",
    ], text)
    currency = _currency_symbol(explicit)
    if currency:
        return currency

    # 2) Importes propios de la póliza/proforma. Se prioriza la zona inicial,
    # donde están Sumario, Convenio de Pago y Condiciones Particulares.
    head = text[:18000]
    amount_symbol = _first([
        r"Prima\s+Comercial\s*\+\s*IGV\s*(US\s*\$|S\s*/\.?)",
        r"Prima\s+Comercial(?:\s*\([^\n]*\))?\s*(US\s*\$|S\s*/\.?)",
        r"Prima\s+Total\s*:\s*(US\s*\$|S\s*/\.?)",
        r"Monto\s*\((US\s*\$|S\s*/\.?)\)",
    ], head)
    currency = _currency_symbol(amount_symbol)
    if currency:
        return currency

    # 3) Texto explícito cercano al producto/código SBS como último respaldo.
    head_norm = _norm(head)
    if "CODIGO SBS" in head_norm and re.search(r"CODIGO\s+SBS[^\n]{0,100}\bSOLES\b", head, re.I):
        return "S/."
    return None


def _extract_pdf_ramo(text: str) -> str | None:
    ramo = _first([
        r"Datos\s+de\s+la\s+P[oó]liza[\s\S]{0,500}?\bRamo\s*:\s*(.+?)(?=Vigencia|Oficina|Datos|\n)",
        r"\bP[oó]liza\s+N?[°ºo]?\s*[:#]?\s*\d{5,}[\s\S]{0,180}?\bRamo\s*:\s*(.+?)(?=Vigencia|Oficina|Datos|\n)",
    ], text[:18000])
    return ramo.strip(" :-") if ramo else None


def _extract_client(text: str) -> str | None:
    head = text[:18000]
    value = _first([
        r"Datos\s+del\s+Asegurado[\s\S]{0,600}?Nombre\s+o\s+Raz[oó]n\s+Social\s*:\s*(.+?)(?=Direcci[oó]n\s*:|RUC\s*:|DNI/RUC\s*:|Cronograma|Detalle\s+de\s+la\s+Prima|\n)",
        r"Datos\s+del\s+Contratante[\s\S]{0,600}?Nombre\s+o\s+Raz[oó]n\s+Social\s*:\s*(.+?)(?=Direcci[oó]n\s*:|RUC\s*:|DNI/RUC\s*:|Detalle\s+de\s+la\s+Prima|Datos\s+del\s+Asegurado|\n)",
        r"\bAsegurado\s*:\s*(.+?)(?=Direcci[oó]n\s*:|RUC\s*:|DNI/RUC\s*:|\n)",
        r"\bContratante\s*:\s*(.+?)(?=Direcci[oó]n\s*:|RUC\s*:|DNI/RUC\s*:|\n)",
        r"Señores\s*\n\s*([^\n]{3,180})",
    ], head)
    return value.strip(" ,.-") if value else None


def _extract_client_ruc(text: str) -> str | None:
    """Extrae solo un documento asociado al cliente, nunca el RUC de La Positiva."""
    head = text[:18000]
    candidates: list[str] = []
    for pattern in (
        r"Datos\s+del\s+Asegurado[\s\S]{0,800}?\b(?:RUC|DNI/RUC)\s*:\s*(\d{8,11})\b",
        r"Datos\s+del\s+Contratante[\s\S]{0,800}?\b(?:RUC|DNI/RUC)\s*:\s*(\d{8,11})\b",
        r"Nombre\s+o\s+Raz[oó]n\s+Social\s*:[^\n]{0,180}\b(?:RUC|DNI/RUC)\s*:\s*(\d{8,11})\b",
    ):
        match = re.search(pattern, head, re.I)
        if match:
            candidates.append(match.group(1))
    return next((value for value in candidates if value != _LA_POSITIVA_RUC), None)


def _rc_has_extracontractual_product(text: str) -> bool:
    """Busca la señal de producto en la zona de Coberturas, no en cláusulas genéricas."""
    head = text[:18000]
    coverage = _first([
        r"Coberturas(?:\s*\(Continuaci[oó]n\))?\s*\n\s*Descripci[oó]n\s*\n\s*([^\n]{3,160})",
        r"Coberturas[\s\S]{0,400}?Descripci[oó]n[\s\S]{0,120}?(Responsabilidad\s+Civil\s+Extracontractual)(?![A-Za-zÁÉÍÓÚáéíóú])",
    ], head)
    return bool(coverage and "EXTRACONTRACTUAL" in _norm(coverage))


def _map_product(
    ramo_txt: str,
    text: str,
    moneda: str | None,
) -> tuple[str | None, str | None, bool, str | None]:
    ramo = _norm(ramo_txt)

    if ramo == "RESPONSABILIDAD CIVIL":
        # Regla de negocio indicada para La Positiva: en dólares se ha observado
        # el mapeo especial a VEHICULAR / RESPONSABILIDAD CIVIL.
        if moneda == "US$":
            return (
                "VEHICULOS / AUTOMOVILES | VEHICULAR",
                "RESPONSABILIDAD CIVIL",
                True,
                "Responsabilidad Civil en US$: se aplicó el mapeo especial conocido; revisar ramo/producto creado.",
            )
        # En soles, EXTRA CONTRACTUAL se acepta solo cuando aparece como
        # descripción de cobertura principal, no por menciones en cláusulas.
        if _rc_has_extracontractual_product(text):
            return "RESPONSABILIDAD CIVIL", "EXTRA CONTRACTUAL", False, None
        return "RESPONSABILIDAD CIVIL", "RESPONSABILIDAD CIVIL", False, None

    mappings = {
        "ASISTENCIA MEDICA FAMILIAR": ("ASISTENCIA MEDICA FAMILIAR | SALUD", "ASISTENCIA MEDICA FAMILIAR"),
        "SOAT": ("SOAT", "SOAT"),
        "CAR": ("CAR", "CAR"),
        "VEHICULOS": ("VEHICULOS / AUTOMOVILES | VEHICULAR", "AUTO MODULAR"),
        "DESHONESTIDAD": ("DESHONESTIDAD", "DESHONESTIDAD"),
    }
    mapped = mappings.get(ramo)
    if mapped:
        return mapped[0], mapped[1], False, None
    return None, None, False, f"Ramo La Positiva no mapeado: {ramo_txt}"


def contiene_aviso_la_positiva(text: str, aviso: str) -> bool:
    """Valida el aviso dentro del PDF de La Positiva.

    Los Convenios de Pago suelen contener una tabla ``Cronograma de Pagos``.
    Al extraerla con pypdf, las columnas pueden quedar pegadas, por ejemplo:
    ``3026028467 15/01/2026`` = aviso 302602846 + cupón 1 + fecha.
    También existen variantes donde queda ``74918253676/06/2026``.

    La validación sigue siendo estricta: el aviso debe aparecer como inicio de un
    campo numérico y estar seguido por la estructura de fecha propia del cronograma;
    no se acepta una coincidencia arbitraria en cualquier número largo del PDF.
    """
    ref = str(aviso or "").strip()
    if contiene_referencia_exacta(text, ref):
        return True
    if not ref.isdigit():
        return False

    # Priorizar la zona semántica del cronograma cuando exista. Así hacemos el
    # equivalente a un Ctrl+F, pero contextualizado en la tabla de pagos.
    schedule_blocks: list[str] = []
    for match in re.finditer(r"Cronograma\s+de\s+Pagos", text, re.I):
        start = match.start()
        schedule_blocks.append(text[start:start + 8000])

    hay_cronograma = bool(schedule_blocks)
    hay_estructura = re.compile(
        rf"(?<!\d){re.escape(ref)}(?=(?:\s*\d{{1,2}})?\s*\d{{1,2}}/\d{{1,2}}/\d{{4}})"
    )
    if any(hay_estructura.search(block) for block in schedule_blocks):
        return True

    # Respaldo para documentos donde el encabezado se pierde durante extracción,
    # manteniendo la misma estructura aviso + [número de cupón] + fecha.
    if not hay_cronograma and hay_estructura.search(text):
        return True

    return False


def extraer_datos_pdf_la_positiva(
    path: str | Path,
    registro: LaPositivaRecord,
    *,
    permitir_sin_aviso: bool = False,
) -> LaPositivaPdfData:
    path = Path(path)
    text = _text(path)

    policy = _first([
        r"Datos\s+de\s+la\s+P[oó]liza[\s\S]{0,300}?P[oó]liza\s*N?[°ºo]?\s*:\s*(\d{5,})",
        r"adjuntamos\s+tu\s+p[oó]liza\s+de\s+seguro\s+de\s+[^\n]{1,100}?\s+N[°ºo]\s*(\d{5,})",
        r"p[oó]liza\s*N?[°ºo]?\s*[:#-]?\s*(\d{5,})",
    ], text)
    if not policy and registro.poliza_certf and registro.poliza_certf in text:
        policy = registro.poliza_certf

    # En La Positiva la póliza del TXT es clave fuerte para evitar adjuntos cruzados.
    if policy and str(policy) != str(registro.poliza_certf):
        raise ValueError(
            f"La póliza del PDF ({policy}) no coincide con TXT ({registro.poliza_certf})."
        )
    policy = policy or registro.poliza_certf

    detected_notices = [
        notice for notice in registro.avisos_fusionados
        if contiene_aviso_la_positiva(text, notice)
    ]
    aviso_presente = contiene_aviso_la_positiva(text, registro.aviso_limpio)
    if not aviso_presente and not permitir_sin_aviso:
        raise ValueError(
            f"El PDF La Positiva no contiene el aviso consolidado {registro.aviso_limpio}."
        )

    pdf_ramo = _extract_pdf_ramo(text)
    # El ramo del TXT es el primer validador. Si el PDF declara otro ramo de forma
    # explícita, es más seguro detener el registro que crear una póliza incorrecta.
    if pdf_ramo and _norm(pdf_ramo) != _norm(registro.ramo_txt):
        raise ValueError(
            f"El ramo del PDF ({pdf_ramo}) no coincide con TXT ({registro.ramo_txt})."
        )

    moneda = _currency(text)

    vigencia_inicio = _first([
        r"Vigencia\s*-?\s*Inicio\s*:\s*(\d{1,2}/\d{1,2}/\d{4})",
        r"vigencia\s+inicia(?:\s+el)?\s+(\d{1,2}/\d{1,2}/\d{4})",
        r"Fecha\s+de\s+Efecto\s*:\s*(\d{1,2}/\d{1,2}/\d{4})",
        r"desde\s+(\d{1,2}/\d{1,2}/\d{4})\s+(?:hasta|al)",
    ], text)
    vigencia_fin = _first([
        r"(?:T[eé]rmino|Termino)\s*:\s*(\d{1,2}/\d{1,2}/\d{4})",
        r"(?:vence|vencimiento)(?:\s+el)?\s+(\d{1,2}/\d{1,2}/\d{4})",
        r"(?:hasta|al)\s+(\d{1,2}/\d{1,2}/\d{4})",
    ], text)

    fecha_emision = _first([
        r"fecha\s+de\s+emisi[oó]n\s*[:\-]?\s*(\d{1,2}/\d{1,2}/\d{4})",
        r"emisi[oó]n\s*[:\-]?\s*(\d{1,2}/\d{1,2}/\d{4})",
    ], text)
    if not fecha_emision:
        # Formato real observado: "Miraflores, 21 de Julio de 2025".
        months = {
            "ENERO": 1, "FEBRERO": 2, "MARZO": 3, "ABRIL": 4, "MAYO": 5, "JUNIO": 6,
            "JULIO": 7, "AGOSTO": 8, "SEPTIEMBRE": 9, "SETIEMBRE": 9, "OCTUBRE": 10,
            "NOVIEMBRE": 11, "DICIEMBRE": 12,
        }
        match = re.search(
            r"(?:Miraflores\s*,\s*)?(\d{1,2})\s+de\s+([A-Za-zÁÉÍÓÚáéíóú]+)\s+de\s+(\d{4})(?!\d)",
            text[:5000],
            re.I,
        )
        if match:
            month = months.get(_norm(match.group(2)))
            if month:
                fecha_emision = f"{int(match.group(1)):02d}/{month:02d}/{match.group(3)}"

    cliente = _extract_client(text)
    ruc = _extract_client_ruc(text)

    ramo, producto, review, observation = _map_product(registro.ramo_txt, text, moneda)

    return LaPositivaPdfData(
        aviso_original=registro.aviso_original,
        aviso_limpio=registro.aviso_limpio,
        poliza_certf=str(policy),
        fecha_emision=_date(fecha_emision),
        vigencia_inicio=_date(vigencia_inicio),
        vigencia_fin=_date(vigencia_fin),
        cliente=cliente or registro.cliente,
        ruc=ruc,
        ramo=ramo,
        producto=producto,
        moneda=moneda,
        avisos_detectados=detected_notices,
        ramo_pdf=pdf_ramo,
        requiere_revision_producto=review,
        observacion_producto=observation,
        validado_manual_sin_aviso=bool(permitir_sin_aviso and not aviso_presente),
        advertencia_manual=(
            "El PDF manual no contiene el aviso/cupón. Se aceptó únicamente porque la póliza y el cliente coinciden de forma segura."
            if permitir_sin_aviso and not aviso_presente
            else None
        ),
    )
