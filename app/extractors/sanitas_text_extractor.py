import re
from pathlib import Path

from app.core.credit_note import emparejar_notas_credito, es_nota_credito
from app.core.logger import logger
from app.core.number_parser import parse_decimal_number
from app.core.reference_code import normalizar_referencia_compania
from app.models.sanitas import SanitasRecord


DEFAULT_SANITAS_INPUT_PATH = Path("data/input/sanitas.txt")


def normalizar_aviso_sanitas(aviso_raw: str) -> tuple[str, str]:
    return normalizar_referencia_compania(aviso_raw, "PF-SCTR")


def extraer_registros_sanitas_desde_texto(texto: str) -> list[SanitasRecord]:
    registros: list[SanitasRecord] = []

    patron = re.compile(
        r"(?P<fecha>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<tipo>(?:(?!\d{2}/\d{2}/\d{4}).)*?)\s*-\s*Sanitas(?:\s+Per[uú])?\s*S\.A\.\s+"
        r"(?P<aviso>[A-Z0-9][A-Z0-9._/-]{2,})\s+"
        r"(?P<doclegal>F\d{3}-\s*\d+)\s+"
        r"(?P<prima>-?[\d.,]+)\s+"
        r"(?P<monto_comision>-?[\d.,]+)\s+"
        r"\((?P<porcentaje>[\d.,]+)\s*%\)\s+"
        r"RUC\s*-\s*(?P<ruc>\d{11})\s+"
        r"(?P<cliente>.+?)(?=\n\d{2}/\d{2}/\d{4}|\Z)",
        re.DOTALL | re.IGNORECASE,
    )

    for match in patron.finditer(texto):
        fecha_pago = match.group("fecha")
        tipo_documento = " ".join(match.group("tipo").split())
        aviso_raw = match.group("aviso")
        documento_legal = " ".join(match.group("doclegal").split())
        prima_original = parse_decimal_number(match.group("prima"))
        monto_comision = parse_decimal_number(match.group("monto_comision"))
        porcentaje_comision = parse_decimal_number(match.group("porcentaje"))
        ruc = match.group("ruc")
        cliente = " ".join(match.group("cliente").split())

        aviso_original, aviso_limpio = normalizar_aviso_sanitas(aviso_raw)
        nota_credito = es_nota_credito(tipo_documento)
        prima_neta = -abs(prima_original) if nota_credito else prima_original

        registros.append(
            SanitasRecord(
                aviso_original=aviso_original,
                aviso_limpio=aviso_limpio,
                documento_legal=documento_legal,
                ruc=ruc,
                cliente=cliente,
                prima_neta=prima_neta,
                comision=porcentaje_comision,
                fecha_pago=fecha_pago,
                producto="SALUD",
                tipo_documento=tipo_documento,
                monto_comision=monto_comision,
                es_nota_credito=nota_credito,
            )
        )

    emparejar_notas_credito(registros)
    logger.success(f"Registros Sanitas extraídos desde texto: {len(registros)}")
    return registros


def extraer_registros_sanitas_desde_archivo(
    txt_path: str | Path = DEFAULT_SANITAS_INPUT_PATH,
    encoding: str = "utf-8",
) -> list[SanitasRecord]:
    path = Path(txt_path)
    if not path.exists():
        raise FileNotFoundError(
            f"No existe el TXT Sanitas: {path}. "
            "Crea data/input/sanitas.txt y pega ahí el texto de Sanitas."
        )
    return extraer_registros_sanitas_desde_texto(path.read_text(encoding=encoding))


def convertir_float(valor: str) -> float:
    return parse_decimal_number(valor)
