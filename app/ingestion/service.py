from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .company_registry import CompanyExtractorRegistry, build_default_registry
from .company_ocr_normalizer import build_default_ocr_normalizer_registry
from .normalizer_registry import CompanyOCRNormalizerRegistry
from .input_source import Company, InputType, infer_input_type
from .models import IngestionResult
from .ocr_engine import OCREngine
from .ocr_text_cleaner import clean_ocr_text


class IngestionService:
    """Punto único de entrada para TXT, imágenes y PDF escaneado."""

    def __init__(
        self,
        registry: CompanyExtractorRegistry | None = None,
        ocr_engine: OCREngine | None = None,
        ocr_normalizers: CompanyOCRNormalizerRegistry | None = None,
        generated_dir: str | Path = "data/input/generated",
    ) -> None:
        self.registry = registry or build_default_registry()
        self.ocr_engine = ocr_engine or OCREngine()
        self.ocr_normalizers = (
            ocr_normalizers or build_default_ocr_normalizer_registry()
        )
        self.generated_dir = Path(generated_dir)

    def process(
        self,
        company: Company | str,
        input_type: InputType | str | None = None,
        *,
        text: str | None = None,
        file_path: str | Path | None = None,
        save_generated_text: bool = False,
        first_page: int = 1,
        last_page: int | None = None,
    ) -> IngestionResult:
        parsed_company = Company.parse(company)
        source_path = Path(file_path) if file_path is not None else None
        parsed_type = InputType.parse(input_type) if input_type is not None else self._infer_type(text, source_path)

        raw_text = self._load_text(
            parsed_type,
            text=text,
            source_path=source_path,
            first_page=first_page,
            last_page=last_page,
        )
        clean_text = clean_ocr_text(raw_text) if parsed_type is not InputType.TXT else self._clean_plain_text(raw_text)
        if parsed_type is not InputType.TXT:
            clean_text = self.ocr_normalizers.normalize(parsed_company, clean_text)
        records = self.registry.extract(parsed_company, clean_text)

        warnings: list[str] = []
        if not clean_text:
            warnings.append("No se obtuvo texto de la entrada.")
        if clean_text and not records:
            warnings.append("El texto fue leído, pero el extractor no detectó registros.")
        # Avisos propios del lector (ej. registros que hay que cargar a mano).
        warnings.extend(getattr(records, "advertencias", []))

        generated_path = None
        if save_generated_text and clean_text:
            generated_path = self._save_generated_text(parsed_company, clean_text)

        return IngestionResult(
            company=parsed_company,
            input_type=parsed_type,
            raw_text=raw_text,
            clean_text=clean_text,
            records=records,
            warnings=warnings,
            source_path=source_path,
            generated_text_path=generated_path,
        )

    @staticmethod
    def _infer_type(text: str | None, source_path: Path | None) -> InputType:
        if text is not None:
            return InputType.TXT
        if source_path is not None:
            return infer_input_type(source_path)
        raise ValueError("Debes enviar text o file_path")

    def _load_text(
        self,
        input_type: InputType,
        *,
        text: str | None,
        source_path: Path | None,
        first_page: int,
        last_page: int | None,
    ) -> str:
        if input_type is InputType.TXT:
            if text is not None:
                return text
            if source_path is None:
                raise ValueError("TXT requiere text o file_path")
            return source_path.read_text(encoding="utf-8-sig")

        if source_path is None:
            raise ValueError("IMAGE/PDF_IMAGE requiere file_path")
        return self.ocr_engine.extract_text(source_path, first_page=first_page, last_page=last_page)

    @staticmethod
    def _clean_plain_text(text: str) -> str:
        return text.replace("\r\n", "\n").replace("\r", "\n").strip()

    def _save_generated_text(self, company: Company, text: str) -> Path:
        self.generated_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        target = self.generated_dir / f"{company.value}_ocr_{timestamp}.txt"
        target.write_text(text, encoding="utf-8")
        return target
