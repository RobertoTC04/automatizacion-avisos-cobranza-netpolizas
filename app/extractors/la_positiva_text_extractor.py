from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import replace

from app.core.number_parser import parse_decimal_number
from app.models.la_positiva import LaPositivaRecord


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{2}/\d{2}/\d{4}$")
_NUMBER_RE = re.compile(r"^-?[\d.,]+$")


def _norm(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip().upper()


def _is_header(line: str) -> bool:
    value = _norm(line)
    return all(token in value for token in ("RAMO", "POLIZA", "DOC", "FECHA", "DESCRIPCION", "P.NETA"))


def _clean_notice(value: str) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if not digits:
        raise ValueError(f"Aviso La Positiva sin parte numérica: {value!r}")
    return digits


def _parse_row(line: str) -> LaPositivaRecord | None:
    tokens = line.split()
    if len(tokens) < 9:
        return None

    date_index = next((i for i, token in enumerate(tokens) if _DATE_RE.match(token)), None)
    if date_index is None or date_index < 2:
        return None

    # Los cuatro últimos campos son P.Neta, %Com., Comisión y Dscto.
    if len(tokens) - date_index < 6:
        return None
    tail = tokens[-4:]
    if not all(_NUMBER_RE.match(token) for token in tail):
        return None

    policy = tokens[date_index - 2]
    notice_original = tokens[date_index - 1]
    ramo = " ".join(tokens[: date_index - 2]).strip()
    cliente = " ".join(tokens[date_index + 1 : -4]).strip()
    if not ramo or not cliente:
        return None

    return LaPositivaRecord(
        aviso_original=notice_original,
        aviso_limpio=_clean_notice(notice_original),
        poliza_certf=policy,
        fecha_pago=tokens[date_index],
        prima_neta=parse_decimal_number(tail[0]),
        comision=parse_decimal_number(tail[1]),
        monto_comision=parse_decimal_number(tail[2]),
        descuento=parse_decimal_number(tail[3]),
        ramo_txt=ramo,
        cliente=cliente,
        avisos_fusionados=[_clean_notice(notice_original)],
    )


def _consolidate(records: list[LaPositivaRecord]) -> list[LaPositivaRecord]:
    # Regla La Positiva: una póliza puede contener más de un asegurado/descripción.
    # Solo se fusionan filas que pertenezcan a la misma póliza Y representen el
    # mismo concepto facturado: misma Descripción, P.Neta y Comisión.
    #
    # La descripción se normaliza únicamente para evitar separar por diferencias
    # triviales de mayúsculas, tildes o espacios. Los importes se comparan ya
    # parseados como números.
    groups: dict[tuple[str, str, float, float], list[LaPositivaRecord]] = defaultdict(list)
    for record in records:
        key = (
            str(record.poliza_certf),
            _norm(record.cliente),
            round(float(record.prima_neta), 2),
            round(float(record.monto_comision or 0), 2),
        )
        groups[key].append(record)

    output: list[LaPositivaRecord] = []
    for group in groups.values():
        if len(group) == 1:
            output.append(group[0])
            continue

        notices = [item.aviso_limpio for item in group]
        min_notice = min(notices, key=lambda value: (int(value), value))
        min_record = next(item for item in group if item.aviso_limpio == min_notice)

        total_prima = round(sum(float(item.prima_neta) for item in group), 2)
        total_commission_amount = round(sum(float(item.monto_comision or 0) for item in group), 2)
        total_discount = round(sum(float(item.descuento or 0) for item in group), 2)

        output.append(
            replace(
                min_record,
                aviso_original=min_record.aviso_original,
                aviso_limpio=min_notice,
                prima_neta=total_prima,
                monto_comision=total_commission_amount,
                descuento=total_discount,
                avisos_fusionados=sorted(set(notices), key=lambda value: (int(value), value)),
                cantidad_fusionada=len(group),
            )
        )

    return output


def extraer_registros_la_positiva_desde_texto(texto: str) -> list[LaPositivaRecord]:
    records: list[LaPositivaRecord] = []
    for raw in str(texto or "").replace("\r", "\n").splitlines():
        line = " ".join(raw.split())
        if not line or _is_header(line):
            continue
        parsed = _parse_row(line)
        if parsed:
            records.append(parsed)
    return _consolidate(records)
