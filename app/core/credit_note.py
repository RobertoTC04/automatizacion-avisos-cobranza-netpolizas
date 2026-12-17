from __future__ import annotations

import re
import unicodedata
from typing import Any


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def normalizar_texto(valor: str | None) -> str:
    texto = unicodedata.normalize("NFKD", str(valor or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().upper()


def es_nota_credito(tipo_documento: str | None) -> bool:
    """Detecta semánticamente una Nota de Crédito, sin depender de FN/NC/etc."""
    texto = normalizar_texto(tipo_documento)
    return bool(re.search(r"\bNOTA\s+DE\s+CREDITO\b", texto))


def normalizar_documento_legal(valor: str | None) -> str:
    """Normaliza F002- 04136203 / F002-04136203 para comparación exacta."""
    return re.sub(r"[^A-Z0-9]+", "", normalizar_texto(valor))


def documentos_legales_coinciden(a: str | None, b: str | None) -> bool:
    na = normalizar_documento_legal(a)
    nb = normalizar_documento_legal(b)
    return bool(na and nb and na == nb)


def contiene_documento_legal(texto: str, documento_legal: str | None) -> bool:
    """Valida un documento legal dentro de PDF tolerando espacios/saltos/guiones."""
    objetivo = normalizar_documento_legal(documento_legal)
    if not objetivo:
        return False
    texto_norm = re.sub(r"[^A-Z0-9]+", "", normalizar_texto(texto))
    return objetivo in texto_norm


def _mismo_importe(a: Any, b: Any, tolerancia: float = 0.01) -> bool:
    try:
        return abs(abs(float(a)) - abs(float(b))) <= tolerancia
    except (TypeError, ValueError):
        return False


def aviso_netpolizas_nota_credito(registro: Any) -> str:
    """Devuelve el aviso que NetPólizas registra para una devolución.

    Para Notas de Crédito, la trama guarda únicamente el último bloque numérico
    de la referencia (preservando ceros a la izquierda). Para registros normales
    conserva ``aviso_limpio`` sin cambios.
    """
    aviso_limpio = str(_get(registro, "aviso_limpio") or "").strip()
    if not bool(_get(registro, "es_nota_credito", False)):
        return aviso_limpio

    origen = str(_get(registro, "aviso_original") or aviso_limpio).strip()
    bloques = re.findall(r"\d+", origen)
    return bloques[-1] if bloques else aviso_limpio


def emparejar_notas_credito(registros: list[Any]) -> None:
    """Relaciona devoluciones con su registro SCTR positivo del mismo TXT.

    Criterios exigidos por negocio:
    - mismo documento legal;
    - mismo RUC/identificación;
    - mismo monto del documento sin impuesto (en valor absoluto);
    - mismo monto de comisión broker (en valor absoluto);
    - el lado positivo no es Nota de Crédito y conserva una referencia SCTR.

    Si no hay exactamente una coincidencia, no se fuerza asociación: el workflow
    seguirá el camino Gmail / recuperación manual por documento legal OwO
    """
    positivos = [r for r in registros if not bool(_get(r, "es_nota_credito", False))]

    for nota in registros:
        if not bool(_get(nota, "es_nota_credito", False)):
            continue

        candidatos = []
        for positivo in positivos:
            if "SCTR" not in normalizar_texto(_get(positivo, "aviso_original")):
                continue
            if not documentos_legales_coinciden(
                _get(nota, "documento_legal"), _get(positivo, "documento_legal")
            ):
                continue
            if str(_get(nota, "ruc") or "").strip() != str(_get(positivo, "ruc") or "").strip():
                continue
            if not _mismo_importe(_get(nota, "prima_neta"), _get(positivo, "prima_neta")):
                continue

            monto_nc = _get(nota, "monto_comision")
            monto_pos = _get(positivo, "monto_comision")
            if monto_nc is not None or monto_pos is not None:
                if not _mismo_importe(monto_nc, monto_pos):
                    continue

            # El porcentaje agrega seguridad cuando ambos registros lo traen.
            com_nc = _get(nota, "comision")
            com_pos = _get(positivo, "comision")
            if com_nc is not None and com_pos is not None and not _mismo_importe(com_nc, com_pos):
                continue

            candidatos.append(positivo)

        if len(candidatos) == 1:
            setattr(nota, "aviso_relacionado", str(_get(candidatos[0], "aviso_limpio") or ""))
