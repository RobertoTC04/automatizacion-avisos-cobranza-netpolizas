from __future__ import annotations

from datetime import datetime
import unicodedata
from pathlib import Path
from typing import Any

from .execution_models import ExcelArtifact, ExecutionItem, ExecutionSummary


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _record_index(records: list[Any]) -> dict[str, Any]:
    index: dict[str, Any] = {}
    for record in records:
        for field in ("aviso_original", "aviso_limpio"):
            value = _get(record, field)
            if value:
                index[str(value)] = record
    return index


def _source_record(item: Any, index: dict[str, Any]) -> Any | None:
    for field in ("aviso_original", "aviso_limpio"):
        value = _get(item, field)
        if value and str(value) in index:
            return index[str(value)]
    return None


def _normalizar_identificador(value: Any) -> str:
    texto = unicodedata.normalize("NFKD", str(value or ""))
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch))
    return " ".join(texto.upper().split())


def _cliente_placeholder(value: Any) -> bool:
    normalizado = _normalizar_identificador(value)
    return not normalizado or normalizado in {
        "CLIENTE SIN NOMBRE",
        "SIN NOMBRE",
        "NO IDENTIFICADO",
        "NO IDENTIFICADA",
    }


def _cliente_para_presentacion(item: Any, source: Any | None) -> Any:
    """
    Resuelve exclusivamente el nombre que se expone en el contrato de presentación.

    Pacífico puede llegar desde TXT/OCR con ``Cliente sin nombre`` aunque la columna
    Concepto sí contenga el nombre comercial. El workflow continúa usando su identidad
    validada por documento/PDF; este fallback solo evita mostrar un placeholder engañoso
    en frontend. Un cliente real obtenido por el workflow siempre tiene prioridad.
    """
    cliente = _get(item, "cliente") or _get(source, "cliente")
    if not _cliente_placeholder(cliente):
        return cliente

    compania = _normalizar_identificador(
        _get(item, "compania") or _get(source, "compania")
    )
    if "PACIFICO" not in compania:
        return cliente

    concepto = _get(item, "concepto") or _get(source, "concepto")
    if concepto and not _cliente_placeholder(concepto):
        return concepto

    return cliente


def _pdf_status(item: Any) -> str:
    if str(_get(item, "status", "") or "").upper() == "YA_REGISTRADO":
        return "Ya registrado (omitido)"
    if bool(_get(item, "pdf_duplicado", False)):
        return "PDF duplicado"
    if bool(_get(item, "pdf_subido", False)):
        return "PDF subido"
    return "PDF no subido"


def _recommended_action(status: str | None, item: Any) -> str:
    status = (status or "").upper()
    if status == "YA_REGISTRADO":
        return "Nada que hacer: este aviso ya estaba en NetPolizas y no se volvió a cargar."
    if status == "CLIENTE_NO_EXISTE":
        return "Solicitar la creación del cliente en NetPolizas."
    if status == "PDF_NO_ENCONTRADO_GMAIL":
        # Protecta Vida Ley y SOAT: los PDFs no se buscan en Gmail.
        mensaje = str(_get(item, "message", "") or "")
        if mensaje.startswith("Falta el PDF de la póliza"):
            return "Subir el PDF de la póliza en 'Subir PDFs no encontrados'."
        if mensaje.startswith("Falta la boleta/factura SOAT"):
            return "Descargar la boleta/factura de la plataforma y subirla en 'Subir PDFs no encontrados'."
        return "Revisar si el correo y el PDF correcto existen en Gmail."
    if status == "DATOS_POLIZA_INCOMPLETOS":
        return "Revisar compañía, ramo, producto, comisión y fechas antes de reintentar."
    if status == "ERROR_CREANDO_POLIZA":
        return "Revisar el formulario de póliza o crearla manualmente."
    if status in {"AVISO_NO_ENCONTRADO", "ERROR_AVISO"}:
        return "Revisar el aviso en NetPolizas y volver a ejecutar."
    error = _get(item, "error")
    if error:
        return f"Revisar el error técnico: {error}"
    return ""


def _whatsapp_attention(item: Any, source: Any | None = None) -> str:
    cliente = _cliente_para_presentacion(item, source) or "SIN NOMBRE"
    documento = _get(item, "documento") or _get(source, "ruc") or "SIN IDENTIFICACIÓN"

    return (
        f"Por favor, su apoyo para crear el cliente {cliente}\n"
        f"con número de identificación {documento}.\n"
        "Muchas gracias."
    )


def _format_item(item: Any, source: Any | None, attention: bool = False) -> ExecutionItem:
    status = _get(item, "status")
    prima = _get(source, "prima_neta") if source is not None else None
    fecha = _get(source, "fecha_pago") if source is not None else None

    return ExecutionItem(
        aviso=_get(item, "aviso_original") or _get(source, "aviso_original"),
        poliza=_get(item, "poliza_certf") or _get(source, "poliza_certf"),
        cliente=_cliente_para_presentacion(item, source),
        documento=_get(item, "documento") or _get(source, "ruc"),
        documento_legal=_get(item, "documento_legal") or _get(source, "documento_legal"),
        es_nota_credito=bool(
            _get(item, "es_nota_credito", False) or _get(source, "es_nota_credito", False)
        ),
        prima=prima,
        fecha_pago=fecha,
        compania=_get(item, "compania") or _get(source, "compania"),
        ramo=_get(item, "ramo") or _get(source, "ramo"),
        producto=_get(item, "producto") or _get(source, "producto"),
        moneda=_get(item, "moneda") or _get(source, "moneda"),
        estado=status,
        mensaje=_get(item, "message"),
        accion_recomendada=_recommended_action(status, item),
        pdf_estado=_pdf_status(item),
        poliza_creada=bool(_get(item, "poliza_creada", False)),
        whatsapp_text=_whatsapp_attention(item, source) if attention else None,
    )


def _excel_artifacts(result: Any) -> list[ExcelArtifact]:
    paths: dict[str, Path] = {}

    for collection_name in ("exitosos", "pendientes_cliente", "fallidos"):
        for item in _get(result, collection_name, []) or []:
            path_value = _get(item, "excel_path")
            if not path_value:
                continue
            path = Path(path_value)
            if path.exists() and path.is_file():
                paths[str(path.resolve())] = path

    artifacts: list[ExcelArtifact] = []
    for path in sorted(paths.values(), key=lambda p: p.stat().st_mtime, reverse=True):
        stat = path.stat()
        artifacts.append(
            ExcelArtifact(
                name=path.name,
                path=str(path.resolve()),
                size_bytes=stat.st_size,
                created_at=datetime.fromtimestamp(stat.st_mtime).isoformat(),
            )
        )
    return artifacts


class ResultFormatter:
    """Convierte resultados internos de cualquier compañía a un contrato común."""

    def format(self, company: str, result: Any, input_records: list[Any]) -> ExecutionSummary:
        index = _record_index(input_records)

        exitosos = [
            _format_item(item, _source_record(item, index))
            for item in (_get(result, "exitosos", []) or [])
        ]
        fallidos = [
            _format_item(item, _source_record(item, index))
            for item in (_get(result, "fallidos", []) or [])
        ]
        attention = [
            _format_item(item, _source_record(item, index), attention=True)
            for item in (_get(result, "pendientes_cliente", []) or [])
        ]

        return ExecutionSummary(
            company=company,
            total_detectados=int(_get(result, "total_detectados", len(input_records)) or 0),
            total_con_pdf=int(_get(result, "total_con_pdf", 0) or 0),
            success_count=len(exitosos),
            fallidos_count=len(fallidos),
            pendientes_cliente_count=len(attention),
            exitosos=exitosos,
            fallidos=fallidos,
            requiere_atencion=attention,
            excel_files=_excel_artifacts(result),
        )
