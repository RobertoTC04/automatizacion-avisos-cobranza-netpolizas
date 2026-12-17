from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LaPositivaPdfData:
    aviso_original: str
    aviso_limpio: str
    poliza_certf: str
    fecha_emision: str | None = None
    vigencia_inicio: str | None = None
    vigencia_fin: str | None = None
    compania: str = "LA POSITIVA"
    cliente: str | None = None
    ruc: str | None = None
    ramo: str | None = None
    producto: str | None = None
    moneda: str | None = None
    ramo_pdf: str | None = None
    avisos_detectados: list[str] = field(default_factory=list)
    requiere_revision_producto: bool = False
    observacion_producto: str | None = None
    validado_manual_sin_aviso: bool = False
    advertencia_manual: str | None = None
