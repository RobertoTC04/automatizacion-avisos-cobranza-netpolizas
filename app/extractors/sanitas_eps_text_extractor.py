"""Lectura del texto copiado de la liquidación Sanitas de planes EPS.

Formatos: "Potestativo Familiar" y "Plan Regular". Ambos llegan en la misma
liquidación y se leen juntos. SCTR Salud sigue en sanitas_text_extractor.py,
sin cambios.

Al copiar el PDF, cada registro queda repartido en varias líneas y algunos
códigos salen partidos o pegados ("EPS-\\n00520524", "EPS00525654",
"B002- 00827390"). Por eso se junta todo el texto en una sola línea y se
reconoce cada registro por el orden de sus columnas:

Fecha | Plan | Vigencia | Tipo doc. | Contrato | Nro. documento (EPS-...) |
Doc. legal | Monto doc. | Monto comisión | (% comisión) | DNI/RUC | Cliente
"""

import re

from app.core.logger import logger
from app.core.reference_code import normalizar_referencia_compania
from app.extractors.sanitas_text_extractor import extraer_registros_sanitas_desde_texto
from app.models.sanitas_eps import (
    DEVOLUCIONES_SANITAS_EPS,
    PLANES_SANITAS_EPS,
    PREFIJO_AVISO_SANITAS_EPS,
    SanitasEpsRecord,
)


_FECHA = r"\d{2}/\d{2}/\d{4}"
_PLAN = r"Potestativo\s+Familiar|Plan\s+Regular"

_PATRON_REGISTRO = re.compile(
    rf"(?P<fecha>{_FECHA})\s+"
    rf"(?P<plan>{_PLAN})\s+"
    rf"(?:(?P<vig_inicio>{_FECHA})\s*-\s*(?P<vig_fin>{_FECHA})\s+)?"
    r"(?P<tipo>[A-Z]{2,4})\s+"
    r"(?P<contrato>\d{5,})\s+"
    r"(?P<documento>[A-Z]{1,4}\d{0,3}\s*-?\s*\d{4,})\s+"
    r"(?P<doclegal>[A-Z]{1,2}\d{2,3}\s*-\s*\d{4,})\s+"
    r"(?P<monto>-?[\d.,]+)\s+"
    r"(?P<monto_comision>-?[\d.,]+)\s+"
    r"\(\s*(?P<porcentaje>[\d.,]+)\s*%\s*\)\s+"
    r"(?P<identificacion>\d{8,11})\s+"
    r"(?P<cliente>.+?)"
    rf"(?=\s+{_FECHA}\s+(?:{_PLAN})\b|\s+Fecha\s+Inicio\s+Producto|\s+TOTALES\b|\s+P[aá]gina\s+\d|\s*$)",
    re.IGNORECASE,
)

# Tipos de documento que son un cobro normal (boleta o factura).
_TIPOS_COBRO = {"BOL", "FAC"}


def _monto(valor: str) -> float:
    """Montos de esta liquidación: punto decimal y coma de miles (2,850.850)."""
    return float(valor.replace(",", "").strip())


def _juntar_codigo(valor: str) -> str:
    """'B002- 00827390' -> 'B002-00827390'."""
    return re.sub(r"\s*-\s*", "-", " ".join(valor.split()))


def _nombre_plan(plan_raw: str) -> str:
    return " ".join(plan_raw.split()).upper()


def _prefijo_de(documento: str) -> str:
    """Letras del código: 'EPS-00520524' -> 'EPS'; 'F002-04155019' -> 'F002'."""
    match = re.match(r"([A-Z]+\d*?)-?(?=\d{4,}$)", documento.upper())
    return match.group(1) if match else PREFIJO_AVISO_SANITAS_EPS


class RegistrosConAvisos(list):
    """Lista de registros que además lleva avisos para mostrar en la vista previa."""

    def __init__(self, registros=(), avisos: list[str] | None = None):
        super().__init__(registros)
        self.advertencias = list(avisos or [])


def extraer_registros_sanitas_eps_desde_texto(texto: str) -> RegistrosConAvisos:
    registros = RegistrosConAvisos()
    texto_unido = " ".join(texto.split())

    for match in _PATRON_REGISTRO.finditer(texto_unido):
        plan = _nombre_plan(match.group("plan"))
        tipo = match.group("tipo").upper()
        documento = _juntar_codigo(match.group("documento"))
        es_devolucion = (plan, tipo) in DEVOLUCIONES_SANITAS_EPS

        if tipo not in _TIPOS_COBRO and not es_devolucion:
            # Tipo sin regla de negocio todavía (ej. devolución de Potestativo Familiar).
            # No se carga y se avisa en la vista previa para registrarlo a mano.
            mensaje = (
                f"Sanitas {plan.title()} {tipo} {documento} "
                f"({' '.join(match.group('cliente').split())}, {match.group('monto')}) "
                "no se cargará: regístralo a mano en NetPolizas."
            )
            logger.warning(mensaje)
            registros.advertencias.append(mensaje)
            continue

        prefijo = _prefijo_de(documento)
        aviso_original, aviso_limpio = normalizar_referencia_compania(documento, prefijo)
        ramo, producto = PLANES_SANITAS_EPS[plan]
        prima = _monto(match.group("monto"))
        monto_comision = _monto(match.group("monto_comision"))


        registros.append(
            SanitasEpsRecord(
                aviso_original=aviso_original,
                aviso_limpio=aviso_limpio,
                documento_legal=_juntar_codigo(match.group("doclegal")),
                ruc=match.group("identificacion"),
                cliente=" ".join(match.group("cliente").split()),
                # Una devolución resta: prima en negativo (igual que SCTR).
                prima_neta=-abs(prima) if es_devolucion else prima,
                comision=_monto(match.group("porcentaje")),
                fecha_pago=match.group("fecha"),
                ramo=ramo,
                producto=producto,
                tipo_documento=tipo,
                monto_comision=monto_comision,
                es_nota_credito=es_devolucion,
                plan=plan.title(),
                poliza_certf=match.group("contrato"),
                vigencia_inicio=match.group("vig_inicio"),
                vigencia_fin=match.group("vig_fin"),
                prefijo_aviso=prefijo,
            )
        )

    logger.success(f"Registros Sanitas EPS extraídos desde texto: {len(registros)}")
    return registros


def extraer_registros_sanitas_todos(texto: str) -> RegistrosConAvisos:
    """Lector del botón Sanitas: SCTR Salud (sin cambios) y planes EPS.

    Primero se lee SCTR Salud exactamente como antes; después se agregan los
    registros de Potestativo Familiar y Plan Regular que tenga el mismo texto.
    """
    eps = extraer_registros_sanitas_eps_desde_texto(texto)
    return RegistrosConAvisos(
        extraer_registros_sanitas_desde_texto(texto) + list(eps),
        eps.advertencias,
    )
