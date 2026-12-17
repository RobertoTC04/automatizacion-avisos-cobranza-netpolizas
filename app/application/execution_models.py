from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ExecutionItem:
    aviso: str | None = None
    poliza: str | None = None
    cliente: str | None = None
    documento: str | None = None
    documento_legal: str | None = None
    es_nota_credito: bool = False
    prima: float | None = None
    fecha_pago: str | None = None
    compania: str | None = None
    ramo: str | None = None
    producto: str | None = None
    moneda: str | None = None
    estado: str | None = None
    mensaje: str | None = None
    accion_recomendada: str | None = None
    pdf_estado: str | None = None
    poliza_creada: bool = False
    whatsapp_text: str | None = None
    boleta_estado: str | None = None
    boleta_subida: bool = False
    boleta_mensaje: str | None = None


@dataclass
class ExcelArtifact:
    name: str
    path: str
    size_bytes: int
    created_at: str


@dataclass
class ExecutionSummary:
    company: str
    total_detectados: int
    total_con_pdf: int
    success_count: int
    fallidos_count: int
    pendientes_cliente_count: int
    exitosos: list[ExecutionItem] = field(default_factory=list)
    fallidos: list[ExecutionItem] = field(default_factory=list)
    requiere_atencion: list[ExecutionItem] = field(default_factory=list)
    excel_files: list[ExcelArtifact] = field(default_factory=list)
