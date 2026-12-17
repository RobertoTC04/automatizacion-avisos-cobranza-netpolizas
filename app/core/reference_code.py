from __future__ import annotations

import re


_SEPARATORS = r"\s*[-_./–—]?\s*"


def normalizar_referencia_compania(valor_raw: str, prefijo_historico: str) -> tuple[str, str]:
    """Normaliza una referencia sin usar el prefijo para decidir la compañía.

    Los códigos históricos (PF-SCTR / AC-SCTR) mantienen el comportamiento
    anterior: ``aviso_limpio`` queda solo con el correlativo numérico.
    Cualquier otro código alfanumérico válido se conserva completo para poder
    buscarlo y validarlo exactamente en Gmail, PDF y NetPólizas.
    """
    valor = " ".join(str(valor_raw or "").strip().upper().split())
    valor = re.sub(r"/\d+$", "", valor)
    if not valor:
        raise ValueError("Referencia vacía")

    partes = [re.escape(p) for p in re.split(r"[-_\s]+", prefijo_historico.upper()) if p]
    patron_prefijo = _SEPARATORS.join(partes)
    match = re.search(
        rf"(?:CC{_SEPARATORS})?{patron_prefijo}{_SEPARATORS}(\d+)(?!\d)",
        valor,
        re.IGNORECASE,
    )
    if match:
        correlativo = match.group(1)
        return f"{prefijo_historico.upper()}-{correlativo}", correlativo

    if re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{2,}", valor) and re.search(r"\d", valor):
        return valor, valor

    raise ValueError(f"Referencia no reconocida: {valor_raw}")


def contiene_referencia_exacta(texto: str, referencia: str) -> bool:
    """Busca una referencia completa tolerando separadores/saltos de PDF.

    No acepta coincidencias parciales. Para referencias puramente numéricas
    conserva el soporte a PDFs que duplican visualmente una misma columna y
    pypdf devuelve el aviso repetido de forma consecutiva.
    """
    ref = str(referencia or "").strip().upper()
    if not ref:
        return False

    if ref.isdigit():
        repeated = rf"{re.escape(ref)}(?:\s*{re.escape(ref)})*"
        return re.search(rf"(?<!\d){repeated}(?!\d)", texto) is not None

    partes = [part for part in re.split(r"[^A-Z0-9]+", ref) if part]
    if not partes:
        return False
    patron = _SEPARATORS.join(re.escape(part) for part in partes)
    return re.search(
        rf"(?<![A-Z0-9]){patron}(?![A-Z0-9])",
        texto,
        re.IGNORECASE,
    ) is not None
