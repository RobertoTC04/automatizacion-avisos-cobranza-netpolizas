from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import Lock

from loguru import logger

from app.application import AutomationService
from app.application import confirmaciones
from app.application.execution_models import ExecutionSummary
from app.core.paths import DOWNLOADS as DOWNLOAD_DIR
from app.application.manual_pdf_recovery_service import ManualPdfRecoveryService
from app.application.la_positiva_boleta_service import (
    BoletaUploadRequest,
    LaPositivaBoletaService,
)

from .job_store import JobStore, PreviewSession


class WorkflowRunner:
    """Ejecuta un batch a la vez mediante la capa oficial de aplicación."""

    def __init__(
        self,
        store: JobStore,
        automation_service: AutomationService | None = None,
    ) -> None:
        self.store = store
        self.automation_service = automation_service or AutomationService()
        self.executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="netpolizas",
        )
        self._run_lock = Lock()
        self.manual_pdf_service = ManualPdfRecoveryService(history=self.automation_service.history)
        self.la_positiva_boleta_service = LaPositivaBoletaService()

    def submit(
        self,
        preview: PreviewSession,
        permitir_crear_poliza: bool,
        pdf_paths: list | None = None,
        sin_pdf: dict[str, dict] | None = None,
    ) -> str:
        job = self.store.create_job(
            preview,
            permitir_crear_poliza=permitir_crear_poliza,
        )
        self.store.update_job(job.id, sin_pdf=sin_pdf)
        self.executor.submit(
            self._run,
            job.id,
            preview,
            permitir_crear_poliza,
            pdf_paths,
            sin_pdf,
        )
        return job.id


    def submit_manual_pdfs(
        self,
        original_job_id: str,
        pdf_paths: list,
        sin_pdf: dict[str, dict] | None = None,
    ) -> str:
        original_job = self.store.get_job(original_job_id)
        if original_job is None or original_job.status != "completed":
            raise ValueError("La ejecución original no está disponible")
        preview = self.store.get_preview(original_job.preview_id)
        if preview is None:
            raise ValueError("La vista previa original ya no está disponible")

        retry_records = self._records_missing_pdf(preview.records, original_job.result)
        if not retry_records:
            raise ValueError("No hay registros pendientes por PDF no encontrado en Gmail")

        retry_preview = self.store.create_preview(
            company=preview.company,
            input_type="manual_pdf",
            records=retry_records,
            preview={},
            source_path=None,
        )
        job = self.store.create_job(
            retry_preview,
            permitir_crear_poliza=original_job.permitir_crear_poliza,
            parent_job_id=original_job_id,
        )
        self.store.update_job(job.id, sin_pdf=sin_pdf)
        self.executor.submit(
            self._run_manual_pdfs,
            job.id,
            original_job_id,
            retry_preview,
            pdf_paths,
            original_job.permitir_crear_poliza,
            sin_pdf,
        )
        return job.id


    def submit_reintento_clientes(self, original_job_id: str) -> str:
        """Reintenta los avisos con "Cliente no existe" cuando el cliente ya fue creado.

        No vuelve a revisar si el aviso existe ni a buscar en Gmail: usa los PDFs
        que ya se descargaron o subieron y las fechas "Sin PDF" de la ejecución.
        """
        original_job = self.store.get_job(original_job_id)
        if original_job is None or original_job.status != "completed":
            raise ValueError("La ejecución original no está disponible")
        preview = self.store.get_preview(original_job.preview_id)
        if preview is None:
            raise ValueError("La vista previa original ya no está disponible")

        avisos = {
            self._notice_key(item.aviso)
            for item in (original_job.result.requiere_atencion or [])
            if str(item.estado or "").upper() == "CLIENTE_NO_EXISTE" and item.aviso
        }
        if not avisos:
            raise ValueError("No hay avisos con cliente pendiente de crear")

        records = [
            record for record in preview.records
            if self._notice_key(getattr(record, "aviso_original", None) or getattr(record, "aviso_limpio", None)) in avisos
        ]
        # Los PDFs ya están guardados como <póliza>_<aviso>.pdf.
        pdf_paths = []
        for record in records:
            aviso = str(getattr(record, "aviso_limpio", "") or "")
            encontrados = sorted(DOWNLOAD_DIR.glob(f"*_{aviso}.pdf"), key=lambda p: p.stat().st_mtime)
            if encontrados:
                pdf_paths.append(encontrados[-1])

        # Las fechas "Sin PDF" pueden venir de esta ejecución o de una anterior.
        sin_pdf: dict = {}
        job = original_job
        while job is not None:
            sin_pdf = {**(job.sin_pdf or {}), **sin_pdf}
            job = self.store.get_job(job.parent_job_id) if job.parent_job_id else None

        retry_preview = self.store.create_preview(
            company=preview.company,
            input_type="reintento_clientes",
            records=records,
            preview={},
            source_path=None,
        )
        child = self.store.create_job(
            retry_preview,
            permitir_crear_poliza=original_job.permitir_crear_poliza,
            parent_job_id=original_job_id,
        )
        self.store.update_job(child.id, sin_pdf=sin_pdf or None)
        self.executor.submit(
            self._run_manual_pdfs,
            child.id,
            original_job_id,
            retry_preview,
            pdf_paths,
            original_job.permitir_crear_poliza,
            sin_pdf or None,
            avisos,
            "Reintentando avisos con clientes ya creados",
        )
        return child.id

    def submit_la_positiva_boletas(
        self,
        original_job_id: str,
        uploads: list[BoletaUploadRequest],
    ) -> str:
        original_job = self.store.get_job(original_job_id)
        if original_job is None or original_job.status != "completed":
            raise ValueError("La ejecución original no está disponible")
        if original_job.company != "la_positiva":
            raise ValueError("La carga de boleta/factura solo está disponible para La Positiva")
        if not uploads:
            raise ValueError("Selecciona al menos una boleta/factura")

        preview = self.store.get_preview(original_job.preview_id)
        if preview is None:
            raise ValueError("La vista previa original ya no está disponible")

        successful_keys = {
            (self._notice_key(item.poliza), self._notice_key(item.aviso))
            for item in (original_job.result.exitosos or [])
        }
        for upload in uploads:
            key = (self._notice_key(upload.poliza), self._notice_key(upload.aviso))
            if key not in successful_keys:
                raise ValueError(
                    f"La póliza {upload.poliza} / aviso {upload.aviso} no corresponde a un registro exitoso."
                )

        child = self.store.create_job(
            preview,
            permitir_crear_poliza=original_job.permitir_crear_poliza,
            parent_job_id=original_job_id,
        )
        self.executor.submit(
            self._run_la_positiva_boletas,
            child.id,
            original_job_id,
            uploads,
        )
        return child.id

    def _run_la_positiva_boletas(
        self,
        job_id: str,
        original_job_id: str,
        uploads: list[BoletaUploadRequest],
    ) -> None:
        with self._run_lock:
            self.store.update_job(
                job_id,
                status="running",
                message="Validando y subiendo boletas/facturas de La Positiva",
                started_at=datetime.now(),
            )
            sink_id = logger.add(
                lambda message: self.store.append_log(job_id, str(message).rstrip()),
                level="INFO",
                enqueue=False,
            )
            try:
                original_job = self.store.get_job(original_job_id)
                result = original_job.result
                upload_results = self.la_positiva_boleta_service.execute(uploads)

                by_key = {
                    (self._notice_key(item.poliza), self._notice_key(item.aviso)): item
                    for item in (result.exitosos or [])
                }
                for upload_result in upload_results:
                    key = (
                        self._notice_key(upload_result.poliza),
                        self._notice_key(upload_result.aviso),
                    )
                    item = by_key.get(key)
                    if item is None:
                        continue
                    item.boleta_estado = upload_result.status
                    item.boleta_subida = bool(upload_result.success)
                    item.boleta_mensaje = upload_result.message

                self.store.update_job(
                    original_job_id,
                    result=result,
                )
                self.store.update_job(
                    job_id,
                    status="completed",
                    message="Carga opcional de boletas/facturas finalizada",
                    result=result,
                    finished_at=datetime.now(),
                )
            except Exception as exc:
                logger.exception("Error procesando boletas/facturas La Positiva")
                self.store.update_job(
                    job_id,
                    status="failed",
                    message="La carga de boletas/facturas terminó con error",
                    error=str(exc),
                    finished_at=datetime.now(),
                )
            finally:
                for upload in uploads:
                    try:
                        Path(upload.path).unlink(missing_ok=True)
                    except OSError:
                        pass
                logger.remove(sink_id)

    @staticmethod
    def _notice_key(value) -> str:
        text = str(value or "")
        digits = "".join(character for character in text if character.isdigit())
        return digits or text.strip().upper()

    @classmethod
    def _records_missing_pdf(cls, records: list, result) -> list:
        failed_notices = {
            cls._notice_key(getattr(item, "aviso", ""))
            for item in (getattr(result, "fallidos", []) or [])
            if str(getattr(item, "estado", "") or "").upper() == "PDF_NO_ENCONTRADO_GMAIL"
        }
        return [
            record for record in records
            if cls._notice_key(
                getattr(record, "aviso_limpio", None)
                or getattr(record, "aviso_original", None)
            ) in failed_notices
        ]

    @classmethod
    def _merge_summaries(cls, original: ExecutionSummary, retry: ExecutionSummary) -> ExecutionSummary:
        retried = {
            cls._notice_key(item.aviso)
            for item in retry.exitosos + retry.fallidos + retry.requiere_atencion
        }
        remaining_failures = [
            item for item in original.fallidos
            if cls._notice_key(item.aviso) not in retried
        ]
        excel_by_path = {item.path: item for item in original.excel_files}
        excel_by_path.update({item.path: item for item in retry.excel_files})
        merged = ExecutionSummary(
            company=original.company,
            total_detectados=original.total_detectados,
            total_con_pdf=original.total_con_pdf + retry.total_con_pdf,
            success_count=0,
            fallidos_count=0,
            pendientes_cliente_count=0,
            exitosos=original.exitosos + retry.exitosos,
            fallidos=remaining_failures + retry.fallidos,
            requiere_atencion=[
                item for item in original.requiere_atencion
                if cls._notice_key(item.aviso) not in retried
            ] + retry.requiere_atencion,
            excel_files=list(excel_by_path.values()),
        )
        merged.success_count = len(merged.exitosos)
        merged.fallidos_count = len(merged.fallidos)
        merged.pendientes_cliente_count = len(merged.requiere_atencion)
        return merged

    def _run_manual_pdfs(
        self,
        job_id: str,
        original_job_id: str,
        preview: PreviewSession,
        pdf_paths: list,
        permitir_crear_poliza: bool,
        sin_pdf: dict[str, dict] | None = None,
        avisos_objetivo: set[str] | None = None,
        mensaje: str = "Validando PDFs manuales y reintentando registros",
    ) -> None:
        with self._run_lock:
            self.store.update_job(
                job_id,
                status="running",
                message=mensaje,
                started_at=datetime.now(),
            )
            sink_id = logger.add(
                lambda message: self.store.append_log(job_id, str(message).rstrip()),
                level="INFO",
                enqueue=False,
            )
            try:
                original_job = self.store.get_job(original_job_id)
                failed_notices = avisos_objetivo or {
                    self._notice_key(item.aviso)
                    for item in (original_job.result.fallidos or [])
                    if item.aviso
                }
                records_to_retry = [
                    record
                    for record in preview.records
                    if self._notice_key(
                        getattr(record, "aviso_original", None)
                        or getattr(record, "aviso_limpio", None)
                    ) in failed_notices
                ]
                if not records_to_retry:
                    raise ValueError("No hay registros fallidos pendientes para recuperación manual.")

                def al_cambiar(pregunta):
                    self.store.update_job(
                        job_id,
                        confirmacion=pregunta,
                        message=(
                            "Esperando tu confirmación"
                            if pregunta
                            else mensaje
                        ),
                    )

                with confirmaciones.contexto_ejecucion(job_id, al_cambiar):
                    retry, unused, missing = self.manual_pdf_service.execute(
                        company=preview.company,
                        records=records_to_retry,
                        pdf_paths=pdf_paths,
                        permitir_crear_poliza=permitir_crear_poliza,
                        sin_pdf=sin_pdf,
                    )
                result = self._merge_summaries(original_job.result, retry)
                if unused:
                    self.store.append_log(job_id, "PDF sin coincidencia: " + ", ".join(unused))
                if missing:
                    self.store.append_log(job_id, "Avisos aún sin PDF: " + ", ".join(missing))
                self.store.update_job(
                    job_id,
                    status="completed",
                    message="Reintento finalizado",
                    result=result,
                    finished_at=datetime.now(),
                )
            except Exception as exc:
                logger.exception("Error reintentando con PDFs manuales")
                self.store.update_job(
                    job_id,
                    status="failed",
                    message="El reintento con PDFs manuales terminó con error",
                    error=str(exc),
                    finished_at=datetime.now(),
                )
            finally:
                logger.remove(sink_id)

    def _run(
        self,
        job_id: str,
        preview: PreviewSession,
        permitir_crear_poliza: bool,
        pdf_paths: list | None = None,
        sin_pdf: dict[str, dict] | None = None,
    ) -> None:
        for record in preview.records:
            if getattr(record, "verificado_no_registrado", False):
                record.verificado_no_registrado = False
        with self._run_lock:
            self.store.update_job(
                job_id,
                status="running",
                message="Procesando Gmail, PDFs, Excel y NetPolizas",
                started_at=datetime.now(),
            )

            sink_id = logger.add(
                lambda message: self.store.append_log(
                    job_id,
                    str(message).rstrip(),
                ),
                level="INFO",
                enqueue=False,
            )

            def al_cambiar(items):
                self.store.update_job(
                    job_id,
                    confirmacion=items,
                    message=(
                        "Esperando tu confirmación"
                        if items
                        else "Procesando Gmail, PDFs, Excel y NetPolizas"
                    ),
                )

            try:
                with confirmaciones.contexto_ejecucion(job_id, al_cambiar):
                    if pdf_paths or sin_pdf:
                        result, sin_usar = self.manual_pdf_service.execute_con_pdfs_iniciales(
                            company=preview.company,
                            records=preview.records,
                            pdf_paths=pdf_paths or [],
                            permitir_crear_poliza=permitir_crear_poliza,
                            sin_pdf=sin_pdf,
                        )
                        if sin_usar:
                            self.store.append_log(
                                job_id,
                                "PDF sin aviso coincidente (no se usó): " + ", ".join(sin_usar),
                            )
                    else:
                        result = self.automation_service.execute(
                            company=preview.company,
                            records=preview.records,
                            permitir_crear_poliza=permitir_crear_poliza,
                        )
                self.store.update_job(
                    job_id,
                    status="completed",
                    message="Proceso finalizado",
                    result=result,
                    confirmacion=None,
                    finished_at=datetime.now(),
                )
            except Exception as exc:
                logger.exception("Error ejecutando workflow desde frontend")
                self.store.update_job(
                    job_id,
                    status="failed",
                    message="El proceso terminó con error",
                    error=str(exc),
                    confirmacion=None,
                    finished_at=datetime.now(),
                )
            finally:
                logger.remove(sink_id)
