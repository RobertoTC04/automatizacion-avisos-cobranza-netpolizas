from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4


def serialize(value: Any) -> Any:
    if is_dataclass(value):
        return {key: serialize(item) for key, item in asdict(value).items()}
    if hasattr(value, "model_dump"):
        return serialize(value.model_dump())
    if isinstance(value, dict):
        return {str(key): serialize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [serialize(item) for item in value]
    if hasattr(value, "__dict__"):
        return {
            key: serialize(item)
            for key, item in vars(value).items()
            if not key.startswith("_")
        }
    if hasattr(value, "isoformat") and callable(value.isoformat):
        try:
            return value.isoformat()
        except TypeError:
            pass
    return value


@dataclass
class PreviewSession:
    id: str
    company: str
    input_type: str
    records: list[Any]
    preview: dict[str, Any]
    source_path: str | None
    created_at: datetime = field(default_factory=datetime.now)
    # PDFs de avisos que el usuario subió como entrada (Sanitas "PDF de avisos"):
    # al ejecutar se usan en vez de buscar en Gmail.
    pdf_paths: list[Path] = field(default_factory=list)


@dataclass
class WorkflowJob:
    id: str
    preview_id: str
    company: str
    status: str = "queued"
    message: str = "En cola"
    result: Any = None
    error: str | None = None
    logs: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    permitir_crear_poliza: bool = True
    parent_job_id: str | None = None
    # Pregunta pendiente al usuario mientras la ejecución está en pausa.
    confirmacion: Any = None
    # Avisos que el usuario marcó "Sin PDF" (fechas escritas a mano).
    sin_pdf: Any = None


class JobStore:
    def __init__(self) -> None:
        self._lock = RLock()
        self._previews: dict[str, PreviewSession] = {}
        self._jobs: dict[str, WorkflowJob] = {}

    def create_preview(
        self,
        *,
        company: str,
        input_type: str,
        records: list[Any],
        preview: dict[str, Any],
        source_path: str | None,
        pdf_paths: list[Path] | None = None,
    ) -> PreviewSession:
        session = PreviewSession(
            id=uuid4().hex,
            company=company,
            input_type=input_type,
            records=records,
            preview=preview,
            source_path=source_path,
            pdf_paths=list(pdf_paths or []),
        )
        with self._lock:
            self._previews[session.id] = session
        return session

    def get_preview(self, preview_id: str) -> PreviewSession | None:
        with self._lock:
            return self._previews.get(preview_id)

    def create_job(
        self,
        preview: PreviewSession,
        *,
        permitir_crear_poliza: bool = True,
        parent_job_id: str | None = None,
    ) -> WorkflowJob:
        job = WorkflowJob(
            id=uuid4().hex,
            preview_id=preview.id,
            company=preview.company,
            permitir_crear_poliza=permitir_crear_poliza,
            parent_job_id=parent_job_id,
        )
        with self._lock:
            self._jobs[job.id] = job
        return job

    def get_job(self, job_id: str) -> WorkflowJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def update_job(self, job_id: str, **changes: Any) -> WorkflowJob:
        with self._lock:
            job = self._jobs[job_id]
            for key, value in changes.items():
                setattr(job, key, value)
            return job

    def append_log(self, job_id: str, message: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job.logs.append(message)
                if len(job.logs) > 250:
                    del job.logs[:-250]

    @staticmethod
    def job_payload(job: WorkflowJob) -> dict[str, Any]:
        return {
            "id": job.id,
            "company": job.company,
            "status": job.status,
            "message": job.message,
            "result": serialize(job.result),
            "error": job.error,
            "logs": list(job.logs),
            "created_at": job.created_at.isoformat(),
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "finished_at": job.finished_at.isoformat() if job.finished_at else None,
            "parent_job_id": job.parent_job_id,
            "confirmacion": serialize(job.confirmacion),
        }
