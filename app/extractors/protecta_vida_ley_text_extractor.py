"""Lectura del TXT de la liquidación Protecta Vida Ley Trabajadores.

Cada fila de la liquidación trae:
    Ramo | Póliza | Contratante | Fecha Emisión | Estado | Nro Factura |
    Prima | % Comisión | Comisión | IGV | Total

Se toman la póliza, el contratante, la fecha (fecha de pago), la factura
(F014-798345 -> aviso 798345), la prima (con IGV), el % y la comisión sin IGV.
El IGV y el Total de la comisión no se usan.

Las filas "TOTAL MES ..." no son registros y se ignoran. Las notas de crédito (factura que empieza con FC, por ejemplo FC14-13219) se
cargan igual que los demás registros, con la prima y la comisión en negativo
para que la Trama las marque como devolución. Otras filas negativas no se cargan:
se avisa en la vista previa.
"""

import re

from app.core.logger import logger
from app.extractors.protecta_text_extractor import extraer_registros_desde_texto
from app.extractors.sanitas_eps_text_extractor import RegistrosConAvisos
from app.models.protecta_vida_ley import ProtectaVidaLeyRecord


IGV = 1.18

_NUM = r"-?\s*[\d.,]+"

_PATRON_FILA = re.compile(
    r"Vida\s+Ley\s+Trabajadores\s+"
    r"(?P<poliza>\d{6,12})\s+"
    r"(?P<cliente>.+?)\s+"
    r"(?P<fecha>\d{1,2}/\d{1,2}/\d{4})\s+"
    r"(?P<estado>[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ ]*?)\s+"
    r"(?P<factura>F[A-Z0-9]{2,3}\s*-\s*\d+)\s+"
    rf"S/\s*(?P<prima>{_NUM})\s+"
    r"(?P<porcentaje>[\d.,]+)\s+"
    rf"S/\s*(?P<comision>{_NUM})\s+"
    rf"S/\s*(?P<igv>{_NUM})\s+"
    rf"S/\s*(?P<total>{_NUM})",
    re.IGNORECASE,
)


def _monto(valor: str) -> float:
    """Importes de la liquidación: coma decimal ("257,07", "2583,65", "1.234,56")."""
    texto = valor.replace(" ", "")
    negativo = texto.startswith("-")
    texto = texto.lstrip("-")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", texto):
        texto = texto.replace(".", "")
    numero = float(texto)
    return -numero if negativo else numero


def _fecha(valor: str) -> str:
    dia, mes, anio = valor.split("/")
    return f"{int(dia):02d}/{int(mes):02d}/{anio}"


def extraer_registros_protecta_vida_ley(texto: str) -> RegistrosConAvisos:
    resultado = RegistrosConAvisos()
    plano = " ".join(texto.split())
    vistos: set[str] = set()

    for match in _PATRON_FILA.finditer(plano):
        factura = re.sub(r"\s+", "", match.group("factura")).upper()
        aviso_limpio = factura.split("-", 1)[1]
        cliente = " ".join(match.group("cliente").split())
        prima_total = _monto(match.group("prima"))
        monto_comision = _monto(match.group("comision"))

        # Nota de crédito: se reconoce por la factura FC, aunque la liquidación
        # traiga la prima en positivo y solo la comisión en negativo.
        es_nota_credito = factura.startswith("FC")
        if es_nota_credito:
            prima_total = -abs(prima_total)
            monto_comision = -abs(monto_comision)

        if prima_total < 0 and not es_nota_credito:
            aviso = (
                f"Vida Ley: {factura} de {cliente} (póliza {match.group('poliza')}) es negativa "
                f"({prima_total:.2f}); por ahora no se carga, regístrala a mano."
            )
            logger.warning(aviso)
            resultado.advertencias.append(aviso)
            continue

        if aviso_limpio in vistos:
            logger.warning("Factura Vida Ley repetida en el texto, se usa una sola vez: {}", factura)
            continue
        vistos.add(aviso_limpio)

        resultado.append(
            ProtectaVidaLeyRecord(
                aviso_original=factura,
                aviso_limpio=aviso_limpio,
                documento_legal="",
                ruc="",
                cliente=cliente,
                prima_neta=round(prima_total / IGV, 2),
                comision=_monto(match.group("porcentaje")),
                fecha_pago=_fecha(match.group("fecha")),
                tipo_documento="VIDA LEY TRABAJADORES",
                monto_comision=monto_comision,
                poliza_certf=match.group("poliza"),
                prima_total=prima_total,
                es_nota_credito=es_nota_credito,
            )
        )

    if resultado:
        logger.success(f"Registros Protecta Vida Ley extraídos desde texto: {len(resultado)}")
    return resultado


def extraer_registros_protecta_todos(texto: str) -> RegistrosConAvisos:
    """Botón Protecta: SCTR (igual que siempre), Vida Ley Trabajadores y SOAT."""
    from app.extractors.protecta_soat_text_extractor import extraer_registros_protecta_soat

    resultado = RegistrosConAvisos(extraer_registros_desde_texto(texto))
    for otros in (extraer_registros_protecta_vida_ley(texto), extraer_registros_protecta_soat(texto)):
        resultado.extend(otros)
        resultado.advertencias.extend(otros.advertencias)
    return resultado
