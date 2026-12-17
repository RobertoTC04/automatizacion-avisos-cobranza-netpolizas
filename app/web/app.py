from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Annotated, Any
from uuid import uuid4
import zipfile

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.application import AutomationService, ExcelHistoryService
from app.application import confirmaciones
from app.application.la_positiva_boleta_service import BoletaUploadRequest
from app.extractors.protecta_avisos_pdf import registros_protecta_desde_pdfs
from app.extractors.mapfre_avisos_pdf import registros_mapfre_desde_pdfs
from app.extractors.pacifico_avisos_pdf import registros_pacifico_desde_pdfs
from app.extractors.qualitas_avisos_pdf import registros_qualitas_desde_pdfs
from app.extractors.rimac_avisos_pdf import registros_rimac_desde_pdfs
from app.extractors.sanitas_avisos_pdf import registros_sanitas_desde_pdfs
from app.extractors.liquidacion_comisiones_extractor import (
    extraer_liquidacion_comisiones,
    texto_para_automatizador,
)
from app.ingestion import InputFacade

from .job_store import JobStore
from .workflow_runner import WorkflowRunner


BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path("data/uploads")
OUTPUT_DIR = Path("data/output").resolve()
ALLOWED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
ALLOWED_TEXT_EXTENSIONS = {".txt"}
ALLOWED_PDF_EXTENSIONS = {".pdf"}
MAX_UPLOAD_BYTES = 15 * 1024 * 1024

store = JobStore()
history_service = ExcelHistoryService()
automation_service = AutomationService(history=history_service)
runner = WorkflowRunner(store, automation_service)
facade = InputFacade()


@asynccontextmanager
async def lifespan(_: FastAPI):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    automation_service.startup_cleanup()
    yield


app = FastAPI(
    title="Automatización NetPolizas",
    version="1.1.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    # Cambia cuando se edita el CSS/JS: el navegador no reutiliza una copia vieja.
    version = max(
        int((BASE_DIR / "static" / nombre).stat().st_mtime)
        for nombre in ("styles.css", "app.js")
    )
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"asset_version": version},
    )


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


async def _guardar_pdfs(uploads: list[UploadFile]) -> list[Path]:
    return [ruta for ruta, _nombre in await _guardar_pdfs_con_nombres(uploads)]


async def _guardar_pdfs_con_nombres(uploads: list[UploadFile]) -> list[tuple[Path, str]]:
    """Guarda PDFs sueltos o los PDFs de dentro de un .zip: [(ruta, nombre original)].

    Quálitas entrega cada recibo como un .zip (RFP_poliza_recibo.zip) con la
    boleta en PDF y dos XML: del .zip solo se toman los PDF.
    """
    rutas: list[tuple[Path, str]] = []
    for upload in uploads:
        if not upload.filename:
            continue
        if Path(upload.filename).suffix.lower() != ".zip":
            rutas.append((await _save_upload(upload, ALLOWED_PDF_EXTENSIONS), upload.filename))
            continue

        zip_path = await _save_upload(upload, {".zip"})
        try:
            with zipfile.ZipFile(zip_path) as archivo:
                miembros = [
                    info
                    for info in archivo.infolist()
                    if not info.is_dir() and info.filename.lower().endswith(".pdf")
                ]
                if not miembros:
                    raise HTTPException(
                        status_code=400,
                        detail=f"El archivo {upload.filename} no tiene ningún PDF adentro",
                    )
                for info in miembros:
                    if info.file_size > MAX_UPLOAD_BYTES:
                        raise HTTPException(
                            status_code=400,
                            detail=f"{Path(info.filename).name} (dentro de {upload.filename}) supera 15 MB",
                        )
                    # Solo el nombre del archivo: nunca las carpetas que traiga el .zip.
                    destino = UPLOAD_DIR / f"{uuid4().hex}_{Path(info.filename).name}"
                    destino.write_bytes(archivo.read(info))
                    rutas.append((destino, Path(info.filename).name))
        except zipfile.BadZipFile as exc:
            raise HTTPException(status_code=400, detail=f"{upload.filename} no es un .zip válido") from exc
        finally:
            zip_path.unlink(missing_ok=True)
    return rutas


async def _save_upload(upload: UploadFile, allowed: set[str]) -> Path:
    suffix = Path(upload.filename or "").suffix.lower()
    if suffix not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Formato no permitido: {suffix or 'sin extensión'}",
        )

    content = await upload.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo está vacío")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="El archivo supera 15 MB")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOAD_DIR / f"{uuid4().hex}{suffix}"
    target.write_bytes(content)
    return target


def _anotar_importe_liquidacion(registros: list[Any]) -> None:
    """Guarda en cada registro el importe total de la liquidación (antes de IGV).

    Es la suma de "Importe Comisión" de TODOS los registros, antes de omitir
    alguno. Sirve para ubicar la factura en Comisiones → Factura Comisiones
    cuando no se sabe con certeza la compañía.
    """
    montos = [getattr(registro, "monto_comision", None) for registro in registros]
    if not registros or any(monto is None for monto in montos):
        return
    total = round(sum(float(monto) for monto in montos), 2)
    for registro in registros:
        if hasattr(registro, "importe_liquidacion"):
            registro.importe_liquidacion = total


@app.post("/api/preview")
async def preview(
    company: Annotated[str, Form()],
    input_type: Annotated[str, Form()],
    text: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    try:
        source_path: Path | None = None
        moneda_liquidacion: str | None = None

        if input_type == "avisos_pdf":
            return await _preview_avisos_pdf(company, files or [])

        if input_type == "pdf":
            # PDF de liquidación (Factura Comisiones): se convierte al mismo texto
            # que se pegaría y lo lee el lector de la compañía.
            if file is None or not file.filename:
                raise HTTPException(status_code=400, detail="Selecciona el PDF de la liquidación")
            source_path = await _save_upload(file, ALLOWED_PDF_EXTENSIONS)
            liquidacion = extraer_liquidacion_comisiones(source_path)
            moneda_liquidacion = liquidacion.moneda
            # Quálitas: su lector entiende el texto del PDF tal cual (cada fila
            # en una línea); la tabla tiene encabezados en dos renglones.
            texto_pdf = (
                liquidacion.texto
                if company.strip().lower() == "qualitas"
                else texto_para_automatizador(liquidacion)
            )
            if not texto_pdf.strip():
                raise HTTPException(
                    status_code=400,
                    detail="No se reconoció la tabla de registros en este PDF de liquidación",
                )
            result = facade.process_text(company=company, text=texto_pdf)

        elif input_type == "text":
            if file is not None and file.filename:
                source_path = await _save_upload(file, ALLOWED_TEXT_EXTENSIONS)
                result = facade.process_file(
                    company=company,
                    file_path=source_path,
                )
            else:
                if not text or not text.strip():
                    raise HTTPException(
                        status_code=400,
                        detail="Pega texto o sube un TXT",
                    )
                result = facade.process_text(company=company, text=text)

        elif input_type == "image":
            if file is None or not file.filename:
                raise HTTPException(
                    status_code=400,
                    detail="Selecciona una imagen",
                )
            source_path = await _save_upload(
                file,
                ALLOWED_IMAGE_EXTENSIONS,
            )
            result = facade.process_file(
                company=company,
                file_path=source_path,
                save_generated_text=True,
            )
        else:
            raise HTTPException(
                status_code=400,
                detail="Tipo de entrada inválido",
            )

        payload = facade.preview(result)
        # Moneda de la factura de liquidación: se propone en "Registrar sin PDF".
        if moneda_liquidacion:
            payload["moneda"] = moneda_liquidacion
        _anotar_importe_liquidacion(result.records)
        session = store.create_preview(
            company=result.company.value,
            input_type=result.input_type.value,
            records=result.records,
            preview=payload,
            source_path=str(source_path) if source_path else None,
        )
        payload["preview_id"] = session.id
        return payload

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# Entrada "PDF de avisos" (sin liquidación de comisiones): lector por compañía.
LECTORES_AVISOS_PDF = {
    "sanitas": registros_sanitas_desde_pdfs,
    "protecta": registros_protecta_desde_pdfs,
    "qualitas": registros_qualitas_desde_pdfs,
    "pacifico": registros_pacifico_desde_pdfs,
    "rimac": registros_rimac_desde_pdfs,
    "mapfre": registros_mapfre_desde_pdfs,
}


async def _preview_avisos_pdf(company: str, files: list[UploadFile]) -> dict[str, Any]:
    """Sanitas / Protecta sin liquidación: los registros salen de los PDFs de los avisos.

    Los PDFs quedan guardados en la vista previa; al ejecutar se usan en vez
    de buscar en Gmail.
    """
    compania = company.strip().lower()
    lector = LECTORES_AVISOS_PDF.get(compania)
    if lector is None:
        raise HTTPException(
            status_code=400,
            detail="La entrada PDF de avisos todavía no está disponible para esta compañía",
        )

    subidos = [upload for upload in files if upload.filename]
    if not subidos:
        raise HTTPException(status_code=400, detail="Selecciona uno o más PDFs de avisos")

    # Quálitas: también los .zip de cada recibo (se toma el PDF de adentro).
    guardados = await _guardar_pdfs_con_nombres(subidos)
    leidos = lector([ruta for ruta, _ in guardados], [nombre for _, nombre in guardados])
    if not leidos.registros:
        raise HTTPException(
            status_code=400,
            detail="Ningún PDF se reconoció como aviso. " + " · ".join(leidos.advertencias),
        )

    payload = {
        "company": compania,
        "input_type": "avisos_pdf",
        "records_count": len(leidos.registros),
        "records": [dict(registro.__dict__) for registro in leidos.registros],
        "warnings": leidos.advertencias,
        "generated_text_path": None,
    }
    session = store.create_preview(
        company=compania,
        input_type="avisos_pdf",
        records=leidos.registros,
        preview=payload,
        source_path=None,
        pdf_paths=leidos.pdf_paths,
    )
    payload["preview_id"] = session.id
    return payload


@app.post("/api/run")
async def run_workflow(
    preview_id: Annotated[str, Form()],
    permitir_crear_poliza: Annotated[bool, Form()] = True,
    omitir: Annotated[str | None, Form()] = None,
    pdfs: Annotated[list[UploadFile] | None, File()] = None,
    sin_pdf: Annotated[str | None, Form()] = None,
):
    preview_session = store.get_preview(preview_id)

    if preview_session is None:
        raise HTTPException(
            status_code=404,
            detail="La vista previa expiró",
        )

    # Registros marcados "Omitir" en la vista previa (por ejemplo, avisos ya
    # registrados a mano): no pasan por Gmail, ni por la trama, ni por NetPolizas.
    try:
        indices_omitidos = {int(i) for i in json.loads(omitir)} if omitir else set()
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="Lista de registros omitidos inválida") from exc
    if indices_omitidos:
        restantes = [
            registro
            for indice, registro in enumerate(preview_session.records)
            if indice not in indices_omitidos
        ]
        preview_session = store.create_preview(
            company=preview_session.company,
            input_type=preview_session.input_type,
            records=restantes,
            preview=preview_session.preview,
            source_path=preview_session.source_path,
            pdf_paths=preview_session.pdf_paths,
        )

    if not preview_session.records:
        raise HTTPException(
            status_code=400,
            detail="No hay registros para procesar",
        )

    # PDFs de los avisos subidos antes de ejecutar (Pacífico): se usan en vez
    # de Gmail; la póliza que manda es la del PDF.
    # Quálitas: también se aceptan los .zip de cada recibo (se sacan sus PDF).
    pdf_paths = await _guardar_pdfs(pdfs or [])
    # Sanitas "PDF de avisos": los PDFs ya se subieron en la vista previa.
    pdf_paths = list(preview_session.pdf_paths) + pdf_paths

    # Pacífico "Registrar sin PDF": fechas (y DNI/RUC) escritas en la vista previa.
    try:
        registros_sin_pdf = _parsear_sin_pdf(sin_pdf)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if registros_sin_pdf and preview_session.company.strip().lower() != "pacifico":
        raise HTTPException(status_code=400, detail="'Registrar sin PDF' solo está disponible para Pacífico")

    job_id = runner.submit(
        preview_session,
        permitir_crear_poliza,
        pdf_paths or None,
        registros_sin_pdf or None,
    )
    return {"job_id": job_id, "status": "queued"}


@app.post("/api/jobs/{job_id}/confirmacion")
def confirmar_job(job_id: str, respuesta: Annotated[str, Form()]):
    """Respuesta del usuario a una pausa (por ejemplo, producto de Vida Ley)."""
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Proceso no encontrado")
    try:
        datos = json.loads(respuesta)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="Respuesta inválida") from exc
    if not isinstance(datos, dict):
        raise HTTPException(status_code=400, detail="Respuesta inválida")
    if not confirmaciones.responder(job_id, datos):
        raise HTTPException(status_code=409, detail="Este proceso ya no está esperando confirmación")
    return {"ok": True}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = store.get_job(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Proceso no encontrado",
        )
    return store.job_payload(job)


def _excel_files(result: Any) -> list[Any]:
    if result is None:
        return []
    if isinstance(result, dict):
        return result.get("excel_files", []) or []
    return getattr(result, "excel_files", []) or []



def _fecha_formulario(valor: str) -> str:
    """El navegador envía AAAA-MM-DD; el flujo usa DD/MM/AAAA."""
    valor = (valor or "").strip()
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", valor)
    if match:
        return f"{match.group(3)}/{match.group(2)}/{match.group(1)}"
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", valor):
        return valor
    raise ValueError(f"Fecha inválida: {valor!r}")


def _parsear_sin_pdf(sin_pdf: str | None) -> dict[str, dict]:
    """[{aviso, vigencia_inicio, vigencia_fin, fecha_emision?, moneda, documento?}] → {aviso: {...}}.

    Fechas en DD/MM/AAAA. Sin emisión se usa la vigencia inicio.
    """
    if not sin_pdf:
        return {}
    try:
        items = json.loads(sin_pdf)
    except json.JSONDecodeError as exc:
        raise ValueError("Datos de 'No tiene PDF' inválidos") from exc

    resultado: dict[str, dict] = {}
    for item in items if isinstance(items, list) else []:
        aviso = re.sub(r"\D", "", str(item.get("aviso") or ""))
        if not aviso:
            continue
        inicio = _fecha_formulario(str(item.get("vigencia_inicio") or ""))
        fin = _fecha_formulario(str(item.get("vigencia_fin") or ""))
        if datetime.strptime(inicio, "%d/%m/%Y") > datetime.strptime(fin, "%d/%m/%Y"):
            raise ValueError(f"Aviso {aviso}: la vigencia inicio es posterior a la vigencia fin")
        emision_txt = str(item.get("fecha_emision") or "").strip()
        emision = _fecha_formulario(emision_txt) if emision_txt else inicio
        documento = re.sub(r"\D", "", str(item.get("documento") or ""))
        if documento and len(documento) not in (8, 11):
            raise ValueError(f"Aviso {aviso}: el DNI debe tener 8 dígitos o el RUC 11 ({documento})")
        resultado[aviso] = {
            "vigencia_inicio": inicio,
            "vigencia_fin": fin,
            "fecha_emision": emision,
            "moneda": str(item.get("moneda") or "S/."),
            "documento": documento or None,
        }
    return resultado


@app.post("/api/jobs/{job_id}/manual-pdfs")
async def upload_manual_pdfs(
    job_id: str,
    files: Annotated[list[UploadFile] | None, File()] = None,
    sin_pdf: Annotated[str | None, Form()] = None,
):
    files = [upload for upload in (files or []) if upload.filename]
    try:
        registros_sin_pdf = _parsear_sin_pdf(sin_pdf)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not files and not registros_sin_pdf:
        raise HTTPException(status_code=400, detail="Selecciona al menos un PDF o marca 'No tiene PDF'")

    original_job = store.get_job(job_id)
    if original_job is None or original_job.status != "completed":
        raise HTTPException(status_code=404, detail="La ejecución original no está disponible")

    paths: list[Path] = []
    try:
        paths.extend(await _guardar_pdfs(files))
        retry_job_id = runner.submit_manual_pdfs(job_id, paths, registros_sin_pdf)
        return {"job_id": retry_job_id, "status": "queued"}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc



@app.post("/api/jobs/{job_id}/reintentar-clientes")
def reintentar_clientes(job_id: str):
    """Los clientes que faltaban ya se crearon: se registran solo esos avisos."""
    try:
        retry_job_id = runner.submit_reintento_clientes(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"job_id": retry_job_id, "status": "queued"}


@app.post("/api/jobs/{job_id}/la-positiva-boletas")
async def upload_la_positiva_boletas(
    job_id: str,
    files: Annotated[list[UploadFile], File()],
    targets: Annotated[str, Form()],
):
    original_job = store.get_job(job_id)
    if original_job is None or original_job.status != "completed":
        raise HTTPException(status_code=404, detail="La ejecución original no está disponible")
    if original_job.company != "la_positiva":
        raise HTTPException(
            status_code=400,
            detail="La carga de boleta/factura solo está disponible para La Positiva",
        )
    if not files:
        raise HTTPException(status_code=400, detail="Selecciona al menos una boleta/factura")

    try:
        parsed_targets = json.loads(targets)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Metadatos de boletas inválidos") from exc

    if not isinstance(parsed_targets, list) or len(parsed_targets) != len(files):
        raise HTTPException(
            status_code=400,
            detail="Cada PDF debe estar asociado exactamente a una póliza y aviso",
        )

    requests: list[BoletaUploadRequest] = []
    try:
        for upload, target in zip(files, parsed_targets):
            if not isinstance(target, dict):
                raise ValueError("Destino de boleta inválido")
            poliza = str(target.get("poliza") or "").strip()
            aviso = str(target.get("aviso") or "").strip()
            if not poliza or not aviso:
                raise ValueError("Falta póliza o aviso para asociar una boleta")

            path = await _save_upload(upload, ALLOWED_PDF_EXTENSIONS)
            requests.append(
                BoletaUploadRequest(
                    poliza=poliza,
                    aviso=aviso,
                    path=path,
                    compania=str(target.get("compania") or "LA POSITIVA"),
                    ramo=target.get("ramo"),
                    producto=target.get("producto"),
                    cliente=target.get("cliente"),
                )
            )

        child_job_id = runner.submit_la_positiva_boletas(job_id, requests)
        return {"job_id": child_job_id, "status": "queued"}
    except ValueError as exc:
        for request_item in requests:
            try:
                request_item.path.unlink(missing_ok=True)
            except OSError:
                pass
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.get("/api/jobs/{job_id}/excel/{file_index}")
def download_excel(job_id: str, file_index: int):
    job = store.get_job(job_id)
    if job is None or job.status != "completed":
        raise HTTPException(
            status_code=404,
            detail="Proceso finalizado no encontrado",
        )

    files = _excel_files(job.result)
    if file_index < 0 or file_index >= len(files):
        raise HTTPException(
            status_code=404,
            detail="Excel no encontrado",
        )

    artifact = files[file_index]
    path_value = (
        artifact.get("path")
        if isinstance(artifact, dict)
        else getattr(artifact, "path", None)
    )
    if not path_value:
        raise HTTPException(status_code=404, detail="Ruta de Excel inválida")

    path = Path(path_value).resolve()
    try:
        path.relative_to(OUTPUT_DIR)
    except ValueError as exc:
        raise HTTPException(
            status_code=403,
            detail="Archivo fuera de la carpeta autorizada",
        ) from exc

    if not path.is_file() or path.suffix.lower() != ".xlsx":
        raise HTTPException(status_code=404, detail="Excel no disponible")

    return FileResponse(
        path=path,
        filename=path.name,
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
    )


@app.get("/api/excel-history")
def excel_history(
    company: str | None = None,
    limit: int = 100,
):
    return {
        "items": history_service.list(
            company=company,
            limit=limit,
        )
    }


@app.get("/api/excel-history/{history_id}/download")
def download_history_excel(history_id: int):
    path = history_service.resolve_path(history_id)
    if path is None:
        raise HTTPException(
            status_code=404,
            detail="El Excel ya no está disponible",
        )

    try:
        path.relative_to(OUTPUT_DIR)
    except ValueError as exc:
        raise HTTPException(
            status_code=403,
            detail="Archivo fuera de la carpeta autorizada",
        ) from exc

    if path.suffix.lower() != ".xlsx":
        raise HTTPException(
            status_code=404,
            detail="Archivo inválido",
        )

    return FileResponse(
        path=path,
        filename=path.name,
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
    )
