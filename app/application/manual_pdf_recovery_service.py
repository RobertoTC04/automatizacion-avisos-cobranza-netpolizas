from __future__ import annotations

import re
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from loguru import logger
from app.extractors.mapfre_pdf_extractor import extraer_datos_pdf_mapfre
from app.core.credit_note import contiene_documento_legal
from app.core.pdf_text_cache import extract_pdf_text
from app.core.reference_code import contiene_referencia_exacta
from app.extractors.pacifico_pdf_extractor import extraer_datos_pdf_pacifico
from app.extractors.protecta_pdf_extractor import extraer_datos_pdf_protecta
from app.extractors.rimac_pdf_extractor import extraer_datos_pdf_rimac
from app.extractors.sanitas_pdf_extractor import extraer_datos_pdf_sanitas
from app.extractors.sanitas_eps_pdf_extractor import extraer_datos_pdf_sanitas_eps
from app.workflows.sanitas_planes_workflow import es_registro_sanitas_eps
from app.extractors.protecta_vida_ley_pdf_extractor import extraer_datos_pdf_protecta_vida_ley
from app.models.protecta_vida_ley import es_registro_protecta_vida_ley
from app.extractors.protecta_soat_pdf_extractor import extraer_datos_pdf_protecta_soat
from app.models.protecta_soat import es_registro_protecta_soat
from app.extractors.qualitas_pdf_extractor import extraer_datos_pdf_qualitas
from app.models.pacifico_pdf_data import PacificoPdfData
from app.workflows.pacifico_workflow import fusionar_pdf_data_con_registro_pacifico
from app.workflows.rimac_workflow import fusionar_pdf_data_con_registro_rimac

from .execution_models import ExecutionSummary
from .history_service import ExcelHistoryService
from .result_formatter import ResultFormatter
from .workflow_registry import WorkflowRegistry


DOWNLOAD_DIR = Path("data/downloads")


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _pdf_text(path: Path) -> str:
    return extract_pdf_text(path, mode="plain")


def _contains_exact_notice(text: str, notice: str) -> bool:
    return contiene_referencia_exacta(text, notice)


def _ordenar_pdfs_qualitas(company: str, records: list[Any], pdf_paths: list[Path]) -> list[Path]:
    """Quálitas: separa PDFs de póliza, resuelve Recibo 0000000000 y deja solo los de aviso."""
    if company.strip().lower() != "qualitas" or not pdf_paths:
        return pdf_paths
    from app.application.qualitas_pdfs import preparar_pdfs_qualitas

    avisos, mensajes = preparar_pdfs_qualitas(records, pdf_paths)
    for mensaje in mensajes:
        logger.warning("Quálitas: {}", mensaje)
    return avisos


def _record_notice(record: Any) -> str:
    return str(_get(record, "aviso_limpio") or "")


class _LocalPdfWorkflow:
    def __init__(self, prepared: dict[str, SimpleNamespace]) -> None:
        self.prepared = prepared

    def run(self, record: Any) -> SimpleNamespace:
        notice = _record_notice(record)
        result = self.prepared.get(notice)
        if result is not None:
            return result
        return SimpleNamespace(
            success=False,
            message=f"No se cargó un PDF manual para el aviso {notice}.",
            error=None,
            aviso=notice,
            pdf_path=None,
            pdf_data=None,
        )


class _PdfLocalConRespaldoGmail:
    """Usa el PDF que subió el usuario; si un aviso no tiene, lo busca en Gmail."""

    def __init__(self, prepared: dict[str, SimpleNamespace], respaldo) -> None:
        self.prepared = prepared
        self.respaldo = respaldo

    def run(self, record: Any):
        result = self.prepared.get(_record_notice(record))
        if result is not None:
            return result
        logger.info("Aviso {} sin PDF subido: se busca en Gmail.", _record_notice(record))
        return self.respaldo.run(record)


class ManualPdfRecoveryService:
    """Reintenta registros fallidos usando PDFs locales, sin consultar Gmail."""

    def __init__(
        self,
        workflows: WorkflowRegistry | None = None,
        formatter: ResultFormatter | None = None,
        history: ExcelHistoryService | None = None,
    ) -> None:
        self.workflows = workflows or WorkflowRegistry()
        self.formatter = formatter or ResultFormatter()
        self.history = history or ExcelHistoryService()

    def execute(
        self,
        *,
        company: str,
        records: list[Any],
        pdf_paths: list[Path],
        permitir_crear_poliza: bool,
        sin_pdf: dict[str, dict] | None = None,
    ) -> tuple[ExecutionSummary, list[str], list[str]]:
        pdf_paths = _ordenar_pdfs_qualitas(company, records, pdf_paths)
        prepared, matched_records, unused = self._prepare(company, records, pdf_paths)
        if sin_pdf:
            for record, resultado in self._preparar_sin_pdf(company, records, prepared, sin_pdf):
                prepared[_record_notice(record)] = resultado
                matched_records.append(record)
        if not matched_records:
            notices = ", ".join(_record_notice(item) for item in records)
            raise ValueError(
                "Ningún PDF cargado coincide con los avisos o documentos legales pendientes: " + notices
            )

        workflow = self.workflows.create(company, permitir_crear_poliza)
        if not hasattr(workflow, "pdf_workflow"):
            raise ValueError(f"El workflow {company} no admite recuperación manual de PDF")
        workflow.pdf_workflow = _LocalPdfWorkflow(prepared)

        raw_result = workflow.run(matched_records)
        summary = self.formatter.format(company, raw_result, matched_records)
        self.history.register(company, summary.excel_files)

        matched_notices = {_record_notice(item) for item in matched_records}
        missing = [
            _record_notice(item)
            for item in records
            if _record_notice(item) not in matched_notices
        ]
        return summary, unused, missing

    def execute_con_pdfs_iniciales(
        self,
        *,
        company: str,
        records: list[Any],
        pdf_paths: list[Path],
        permitir_crear_poliza: bool,
        sin_pdf: dict[str, dict] | None = None,
    ) -> tuple[ExecutionSummary, list[str]]:
        """Ejecución normal, pero con los PDFs de aviso que el usuario subió antes.

        Cada PDF se asocia por aviso exacto y se lee su póliza (en Pacífico la
        del PDF manda sobre la de la liquidación). Los avisos marcados
        "Registrar sin PDF" usan las fechas que escribió el usuario. El resto se
        busca en Gmail como siempre.
        """
        pdf_paths = _ordenar_pdfs_qualitas(company, records, pdf_paths)
        prepared, _matched, unused = (
            self._prepare(company, records, pdf_paths) if pdf_paths else ({}, [], [])
        )
        if sin_pdf:
            for record, resultado in self._preparar_sin_pdf(company, records, prepared, sin_pdf):
                prepared[_record_notice(record)] = resultado
        workflow = self.workflows.create(company, permitir_crear_poliza)
        if not hasattr(workflow, "pdf_workflow"):
            raise ValueError(f"El workflow {company} no admite PDFs subidos")
        workflow.pdf_workflow = _PdfLocalConRespaldoGmail(prepared, workflow.pdf_workflow)

        raw_result = workflow.run(records)
        summary = self.formatter.format(company, raw_result, records)
        self.history.register(company, summary.excel_files)
        return summary, unused

    def _prepare(
        self,
        company: str,
        records: list[Any],
        pdf_paths: list[Path],
    ) -> tuple[dict[str, SimpleNamespace], list[Any], list[str]]:
        record_by_notice = {_record_notice(item): item for item in records if _record_notice(item)}
        prepared: dict[str, SimpleNamespace] = {}
        matched_records: list[Any] = []
        unused: list[str] = []

        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

        logger.info(
            "Recuperación manual: {} PDF(s) recibidos para {} aviso(s) pendientes.",
            len(pdf_paths),
            len(record_by_notice),
        )

        for position, pdf_path in enumerate(pdf_paths, start=1):
            logger.info(
                "[{}/{}] Analizando PDF manual: {}",
                position,
                len(pdf_paths),
                pdf_path.name,
            )
            try:
                text = _pdf_text(pdf_path)

                normal_matches = [
                    notice
                    for notice, record in record_by_notice.items()
                    if notice not in prepared
                    and not es_registro_protecta_vida_ley(record)
                    and not bool(_get(record, "es_nota_credito", False))
                    # SOAT: se exige la factura completa (B005-844556), no solo el número.
                    and _contains_exact_notice(
                        text,
                        _get(record, "aviso_original") if es_registro_protecta_soat(record) else notice,
                    )
                ]
                # Protecta Vida Ley: el PDF de la póliza no trae la factura;
                # se une a todas las filas de su póliza (avisos y notas de crédito).
                vida_ley_matches = self._coincidencias_vida_ley(text, record_by_notice, prepared)
                credit_matches = [
                    notice
                    for notice, record in record_by_notice.items()
                    if notice not in prepared
                    and not es_registro_protecta_vida_ley(record)
                    and bool(_get(record, "es_nota_credito", False))
                    and contiene_documento_legal(text, _get(record, "documento_legal"))
                ]

                if len(normal_matches) > 1 or len(credit_matches) > 1:
                    detalles = normal_matches + credit_matches
                    logger.warning(
                        "PDF manual ambiguo {}; coincide con varios registros pendientes: {}",
                        pdf_path.name,
                        ", ".join(detalles),
                    )
                    unused.append(pdf_path.name)
                    continue

                matches = normal_matches + credit_matches + vida_ley_matches
                if not matches:
                    logger.warning(
                        "PDF manual sin coincidencia pendiente por aviso/documento legal: {}",
                        pdf_path.name,
                    )
                    unused.append(pdf_path.name)
                    continue

                preparados_con_archivo = 0
                for notice in matches:
                    record = record_by_notice[notice]
                    is_vida_ley = es_registro_protecta_vida_ley(record)
                    is_credit = bool(_get(record, "es_nota_credito", False)) and not is_vida_ley
                    criterio = (
                        "Documento Legal"
                        if is_credit
                        else "póliza" if is_vida_ley else "aviso exacto"
                    )
                    logger.info(
                        "PDF manual {} asociado a {} por {}.",
                        pdf_path.name,
                        notice,
                        criterio,
                    )

                    try:
                        pdf_data = self._extract(company, record, pdf_path)
                        policy = str(
                            _get(pdf_data, "poliza_certf")
                            or _get(record, "poliza_certf")
                            or "SIN_POLIZA"
                        )
                        safe_policy = re.sub(r"[^A-Za-z0-9._-]+", "_", policy).strip("._")
                        safe_notice = re.sub(r"[^A-Za-z0-9._-]+", "_", notice).strip("._")
                        target = DOWNLOAD_DIR / f"{safe_policy or 'SIN_POLIZA'}_{safe_notice}.pdf"
                        if Path(pdf_path).resolve() != target.resolve():
                            shutil.copy2(pdf_path, target)
                    except Exception as exc:
                        logger.exception(
                            "No se pudo preparar el PDF manual {} para {}: {}",
                            pdf_path.name,
                            notice,
                            exc,
                        )
                        continue

                    prepared[notice] = SimpleNamespace(
                        success=True,
                        status="PDF_MANUAL_PREPARADO",
                        message=(
                            "PDF manual validado por Documento Legal para Nota de Crédito."
                            if is_credit
                            else "PDF manual validado por póliza."
                            if is_vida_ley
                            else "PDF manual validado por aviso exacto."
                        ),
                        aviso=notice,
                        aviso_original=_get(record, "aviso_original"),
                        aviso_limpio=notice,
                        poliza_certf=_get(pdf_data, "poliza_certf"),
                        cliente=_get(pdf_data, "cliente") or _get(record, "cliente"),
                        documento=_get(pdf_data, "ruc") or _get(record, "ruc"),
                        pdf_path=target,
                        pdf_data=pdf_data,
                        error=None,
                    )
                    matched_records.append(record)
                    preparados_con_archivo += 1
                    logger.success(
                        "PDF manual preparado correctamente: archivo={} | aviso={} | póliza={} | criterio={}",
                        pdf_path.name,
                        notice,
                        policy,
                        criterio,
                    )

                if preparados_con_archivo == 0:
                    unused.append(pdf_path.name)

            except Exception as exc:
                logger.exception(
                    "No se pudo analizar el PDF manual {}: {}",
                    pdf_path.name,
                    exc,
                )
                unused.append(pdf_path.name)

        logger.info(
            "Recuperación manual preparada: coincidentes={} | sin usar={} | pendientes={}",
            len(matched_records),
            len(unused),
            len(record_by_notice) - len(matched_records),
        )
        return prepared, matched_records, unused

    @staticmethod
    def _preparar_sin_pdf(
        company: str,
        records: list[Any],
        prepared: dict[str, SimpleNamespace],
        sin_pdf: dict[str, dict],
    ) -> list[tuple[Any, SimpleNamespace]]:
        """Registros que el usuario marcó "No tiene PDF" con sus fechas de vigencia.

        Se crean póliza y aviso igual que con PDF, pero sin subir archivo. La fecha
        de emisión es la que escribió el usuario (si no, la vigencia inicio) y la
        prima total, prima neta x 1.18. El DNI/RUC, si lo escribió, se usa para
        buscar al cliente (si no, se busca por el nombre de la liquidación).
        """
        if company.strip().lower() != "pacifico":
            raise ValueError("La opción 'No tiene PDF' por ahora solo está disponible para Pacífico.")

        preparados = []
        for record in records:
            notice = _record_notice(record)
            datos = sin_pdf.get(notice)
            if not datos or notice in prepared:
                continue
            inicio, fin = datos.get("vigencia_inicio"), datos.get("vigencia_fin")
            if not inicio or not fin:
                logger.warning("Aviso {} marcado sin PDF pero sin fechas de vigencia; se omite.", notice)
                continue

            emision = datos.get("fecha_emision") or inicio
            prima_neta = float(_get(record, "prima_neta") or 0)
            pdf_data = PacificoPdfData(
                aviso_original=_get(record, "aviso_original") or notice,
                aviso_limpio=notice,
                poliza_certf=str(_get(record, "poliza_certf") or ""),
                fecha_emision=emision,
                vigencia_inicio=inicio,
                vigencia_fin=fin,
                compania=_get(record, "compania"),
                ramo=_get(record, "ramo"),
                producto=_get(record, "producto"),
                concepto=_get(record, "concepto"),
                cliente=_get(record, "cliente"),
                ruc=datos.get("documento") or None,
                moneda=datos.get("moneda") or "S/.",
                prima_neta=prima_neta,
                prima_total=round(prima_neta * 1.18, 2),
            )
            logger.info(
                "Aviso {} sin PDF: se registrará con vigencia {} - {} (emisión {}).",
                notice,
                inicio,
                fin,
                emision,
            )
            preparados.append((
                record,
                SimpleNamespace(
                    success=True,
                    status="SIN_PDF_FECHAS_MANUALES",
                    message="Registro sin PDF: vigencia ingresada manualmente.",
                    aviso=notice,
                    aviso_original=_get(record, "aviso_original"),
                    aviso_limpio=notice,
                    poliza_certf=pdf_data.poliza_certf,
                    cliente=pdf_data.cliente,
                    documento=pdf_data.ruc,
                    pdf_path=None,
                    pdf_data=pdf_data,
                    sin_pdf=True,
                    error=None,
                ),
            ))
        return preparados

    @staticmethod
    def _coincidencias_vida_ley(text: str, record_by_notice: dict, prepared: dict) -> list[str]:
        """Filas Vida Ley pendientes cuya póliza está en el PDF.

        El cuadro de póliza es el mismo para todos los avisos de esa póliza, así que
        un solo PDF sirve para todas sus filas (cada una conserva su aviso y su prima).
        """
        polizas_pdf = set(re.findall(r"P.LIZA\s*:\s*(\d{6,12})", text))
        if not polizas_pdf:
            return []
        return [
            notice
            for notice, record in record_by_notice.items()
            if notice not in prepared
            and es_registro_protecta_vida_ley(record)
            and _get(record, "poliza_certf") in polizas_pdf
        ]

    @staticmethod
    def _extract(company: str, record: Any, path: Path) -> Any:
        key = company.strip().lower()
        notice = _record_notice(record)
        is_credit = bool(_get(record, "es_nota_credito", False))

        # En una Nota de Crédito el PDF manual se valida por Documento Legal.
        # Si el propio código FN/NC está dentro del PDF se usa como hint; si no,
        # se permite extraer el aviso SCTR del PDF base sin convertirlo en la clave
        # lógica de la devolución.
        hint = _get(record, "aviso_original") or notice
        if is_credit:
            text = _pdf_text(path)
            hint = hint if _contains_exact_notice(text, str(hint)) else None

        if key == "protecta" and es_registro_protecta_vida_ley(record):
            # Vida Ley Trabajadores: PDF de la póliza (condiciones particulares).
            data = extraer_datos_pdf_protecta_vida_ley(path)
            data.aviso_original = _get(record, "aviso_original")
            data.aviso_limpio = notice
            if not _get(record, "ruc"):
                record.ruc = data.ruc or ""
        elif key == "protecta" and es_registro_protecta_soat(record):
            # SOAT: boleta/factura descargada de la plataforma (DNI/RUC, vigencia, emisión).
            data = extraer_datos_pdf_protecta_soat(path)
            data.aviso_original = _get(record, "aviso_original")
            data.aviso_limpio = notice
            if not _get(record, "ruc"):
                record.ruc = data.ruc or ""
        elif key == "protecta":
            data = extraer_datos_pdf_protecta(path, aviso_hint=hint)
        elif key == "qualitas":
            # Boleta/factura del recibo: el aviso es el número de recibo.
            data = extraer_datos_pdf_qualitas(path)
            if not _get(record, "ruc"):
                record.ruc = data.ruc or ""
        elif key == "sanitas" and es_registro_sanitas_eps(record):
            # Potestativo Familiar / Plan Regular: boleta o factura EPS.
            data = extraer_datos_pdf_sanitas_eps(path, aviso_hint=hint)
        elif key == "sanitas":
            data = extraer_datos_pdf_sanitas(path, aviso_hint=hint)
        elif key == "pacifico":
            data = extraer_datos_pdf_pacifico(
                path,
                aviso_limpio_hint=notice,
                poliza_hint=_get(record, "poliza_certf"),
                compania_hint=_get(record, "compania"),
                prod_hint=_get(record, "prod") or _get(record, "producto"),
                ram_hint=_get(record, "ram") or _get(record, "ramo"),
                concepto_hint=_get(record, "concepto"),
            )
            data = fusionar_pdf_data_con_registro_pacifico(record, data)
        elif key == "rimac":
            data = extraer_datos_pdf_rimac(
                path,
                aviso_limpio_hint=notice,
                aviso_original_hint=_get(record, "aviso_original"),
                poliza_hint=_get(record, "poliza_certf"),
                producto_txt_hint=_get(record, "producto_txt"),
            )
            data = fusionar_pdf_data_con_registro_rimac(record, data)
        elif key == "mapfre":
            data = extraer_datos_pdf_mapfre(
                path,
                aviso_hint=notice,
                poliza_hint=_get(record, "poliza_certf"),
                compania_hint=_get(record, "compania"),
                nombre_ramo_hint=_get(record, "nombre_ramo") or _get(record, "ramo"),
            )
        else:
            raise ValueError(f"Compañía no soportada: {company}")

        extracted_notice = str(_get(data, "aviso_limpio") or "")
        if not is_credit and extracted_notice and extracted_notice != notice:
            raise ValueError(
                f"El aviso extraído del PDF ({extracted_notice}) no coincide con {notice}."
            )
        return data
