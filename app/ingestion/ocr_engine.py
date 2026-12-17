from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Sequence

from .exceptions import OCRDependencyError, OCRProcessingError
from .input_source import IMAGE_EXTENSIONS, PDF_EXTENSIONS


@dataclass(frozen=True)
class OCRToken:
    text: str
    confidence: float
    left: float
    right: float
    top: float
    bottom: float

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        return max(1.0, self.bottom - self.top)


class OCREngine:
    """OCR local y escalable.

    PaddleOCR es el motor principal porque conserva mejor la ubicación visual
    de tablas. EasyOCR queda como respaldo automático y también permite usar
    los lectores simulados de las pruebas existentes.

    El motor solo devuelve texto ordenado. No contiene lógica de compañías,
    Excel, Gmail, Playwright ni NetPolizas.
    """

    def __init__(
        self,
        languages: tuple[str, ...] = ("es",),
        gpu: bool = False,
        poppler_path: str | Path | None = None,
        pdf_dpi: int = 220,
        reader: Any | None = None,
        minimum_confidence: float = 0.10,
        line_tolerance_factor: float = 0.58,
        backend: str = "paddle",
        fallback_to_easyocr: bool = True,
        image_scale: int = 3,
    ) -> None:
        self.languages = languages
        self.gpu = gpu
        self.poppler_path = Path(poppler_path) if poppler_path else self._env_poppler_path()
        self.pdf_dpi = pdf_dpi
        self._easy_reader = reader
        self._paddle_reader: Any | None = None
        self.minimum_confidence = minimum_confidence
        self.line_tolerance_factor = line_tolerance_factor
        self.backend = backend.strip().lower()
        self.fallback_to_easyocr = fallback_to_easyocr
        self.image_scale = max(1, int(image_scale))

        if self.backend not in {"paddle", "easyocr"}:
            raise ValueError("backend debe ser 'paddle' o 'easyocr'")

    @staticmethod
    def _env_poppler_path() -> Path | None:
        value = os.getenv("POPPLER_PATH", "").strip()
        return Path(value) if value else None

    def _get_easy_reader(self) -> Any:
        if self._easy_reader is not None:
            return self._easy_reader
        try:
            import easyocr
        except ImportError as exc:
            raise OCRDependencyError(
                "EasyOCR no está instalado. Ejecuta: pip install easyocr Pillow"
            ) from exc
        self._easy_reader = easyocr.Reader(list(self.languages), gpu=self.gpu)
        return self._easy_reader

    def _get_paddle_reader(self) -> Any:
        if self._paddle_reader is not None:
            return self._paddle_reader
        try:
            from paddleocr import PaddleOCR
        except ImportError as exc:
            raise OCRDependencyError(
                "PaddleOCR no está instalado. Ejecuta: "
                "pip install paddlepaddle paddleocr"
            ) from exc

        language = self.languages[0] if self.languages else "es"
        self._paddle_reader = PaddleOCR(
            lang=language,
            enable_mkldnn=False,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=False,
        )
        return self._paddle_reader

    def extract_text(
        self,
        file_path: str | Path,
        first_page: int = 1,
        last_page: int | None = None,
    ) -> str:
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"No existe el archivo de entrada: {path}")

        suffix = path.suffix.lower()
        if suffix in IMAGE_EXTENSIONS:
            return self._extract_image(path)
        if suffix in PDF_EXTENSIONS:
            return self._extract_pdf(path, first_page=first_page, last_page=last_page)
        raise OCRProcessingError(f"Formato OCR no soportado: {suffix}")

    def _extract_image(self, path: Path) -> str:
        if self.backend == "easyocr" or self._easy_reader is not None:
            return self._extract_image_easyocr(path)

        try:
            return self._extract_image_paddle(path)
        except Exception as paddle_error:
            if not self.fallback_to_easyocr:
                raise OCRProcessingError(
                    f"PaddleOCR no pudo procesar {path.name}: {paddle_error}"
                ) from paddle_error
            try:
                return self._extract_image_easyocr(path)
            except Exception as easy_error:
                raise OCRProcessingError(
                    f"No se pudo procesar {path.name}. "
                    f"PaddleOCR: {paddle_error}. EasyOCR: {easy_error}"
                ) from easy_error

    def _extract_image_paddle(self, path: Path) -> str:
        prepared_path = self._prepare_image(path)
        delete_after = prepared_path != path
        try:
            results = self._get_paddle_reader().predict(str(prepared_path))
            tokens = self._tokens_from_paddle_results(results)
            if not tokens:
                raise OCRProcessingError("PaddleOCR no devolvió texto.")
            return self._reconstruct_visual_lines(tokens)
        finally:
            if delete_after:
                prepared_path.unlink(missing_ok=True)

    def _prepare_image(self, path: Path) -> Path:
        """Amplía y mejora contraste sin alterar el contenido del documento."""
        try:
            from PIL import Image, ImageEnhance, ImageFilter
        except ImportError as exc:
            raise OCRDependencyError(
                "Pillow no está instalado. Ejecuta: pip install Pillow"
            ) from exc

        with Image.open(path) as source:
            image = source.convert("RGB")
            if self.image_scale > 1:
                image = image.resize(
                    (image.width * self.image_scale, image.height * self.image_scale),
                    Image.Resampling.LANCZOS,
                )
            image = ImageEnhance.Contrast(image).enhance(1.35)
            image = ImageEnhance.Sharpness(image).enhance(1.30)
            image = image.filter(ImageFilter.SHARPEN)

            handle = tempfile.NamedTemporaryFile(
                prefix="netpolizas_ocr_", suffix=".png", delete=False
            )
            temp_path = Path(handle.name)
            handle.close()
            image.save(temp_path, format="PNG")
            return temp_path

    def _extract_image_easyocr(self, path: Path) -> str:
        try:
            detections = self._get_easy_reader().readtext(
                str(path), detail=1, paragraph=False
            )
        except Exception as exc:
            raise OCRProcessingError(
                f"EasyOCR no pudo procesar la imagen {path.name}: {exc}"
            ) from exc
        tokens = [
            token
            for token in (self._easy_item_to_token(item) for item in detections)
            if token is not None
        ]
        return self._reconstruct_visual_lines(tokens)

    def _extract_pdf(self, path: Path, first_page: int, last_page: int | None) -> str:
        try:
            from pdf2image import convert_from_path
        except ImportError as exc:
            raise OCRDependencyError(
                "El soporte PDF es opcional. Instala pdf2image y configura POPPLER_PATH."
            ) from exc

        if first_page < 1:
            raise ValueError("first_page debe ser mayor o igual a 1")
        if last_page is not None and last_page < first_page:
            raise ValueError("last_page no puede ser menor que first_page")

        kwargs: dict[str, Any] = {"dpi": self.pdf_dpi, "first_page": first_page}
        if last_page is not None:
            kwargs["last_page"] = last_page
        if self.poppler_path is not None:
            kwargs["poppler_path"] = str(self.poppler_path)

        page_paths: list[Path] = []
        try:
            pages = convert_from_path(str(path), **kwargs)
            texts: list[str] = []
            for page in pages:
                handle = tempfile.NamedTemporaryFile(
                    prefix="netpolizas_pdf_", suffix=".png", delete=False
                )
                page_path = Path(handle.name)
                handle.close()
                page.save(page_path, format="PNG")
                page_paths.append(page_path)
                texts.append(self._extract_image(page_path))
            return "\n\f\n".join(texts)
        except Exception as exc:
            hint = " Configura POPPLER_PATH si Poppler no está en el PATH."
            raise OCRProcessingError(
                f"No se pudo procesar el PDF {path.name}.{hint} {exc}"
            ) from exc
        finally:
            for page_path in page_paths:
                page_path.unlink(missing_ok=True)

    def _tokens_from_paddle_results(self, results: Iterable[Any]) -> list[OCRToken]:
        tokens: list[OCRToken] = []
        for result in results:
            payload = self._paddle_payload(result)
            texts = self._as_list(payload.get("rec_texts"))
            scores = self._as_list(payload.get("rec_scores"))
            boxes = self._as_list(payload.get("rec_boxes"))
            if not boxes:
                boxes = self._as_list(payload.get("rec_polys"))

            for index, text in enumerate(texts):
                box = boxes[index] if index < len(boxes) else None
                score = scores[index] if index < len(scores) else 1.0
                token = self._paddle_item_to_token(box, text, score)
                if token is not None:
                    tokens.append(token)
        return tokens

    @staticmethod
    def _paddle_payload(result: Any) -> dict[str, Any]:
        data: Any = result

        if hasattr(result, "json"):
            candidate = result.json
            data = candidate() if callable(candidate) else candidate
        elif hasattr(result, "res"):
            data = {"res": result.res}

        if not isinstance(data, dict):
            try:
                data = dict(data)
            except Exception:
                return {}

        payload = data.get("res", data)
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _as_list(value: Any) -> list[Any]:
        if value is None:
            return []
        if hasattr(value, "tolist"):
            return value.tolist()
        if isinstance(value, list):
            return value
        if isinstance(value, tuple):
            return list(value)
        return [value]

    def _reconstruct_visual_lines(self, tokens: Sequence[OCRToken]) -> str:
        accepted = [
            token for token in tokens
            if token.text.strip() and token.confidence >= self.minimum_confidence
        ]
        if not accepted:
            return ""

        typical_height = median(token.height for token in accepted)
        tolerance = max(5.0, typical_height * self.line_tolerance_factor)
        accepted.sort(key=lambda token: (token.center_y, token.left))

        rows: list[list[OCRToken]] = []
        row_centers: list[float] = []

        for token in accepted:
            best_index: int | None = None
            best_distance: float | None = None
            for index, center in enumerate(row_centers):
                distance = abs(token.center_y - center)
                if distance <= tolerance and (
                    best_distance is None or distance < best_distance
                ):
                    best_index = index
                    best_distance = distance

            if best_index is None:
                rows.append([token])
                row_centers.append(token.center_y)
            else:
                rows[best_index].append(token)
                row_centers[best_index] = sum(
                    item.center_y for item in rows[best_index]
                ) / len(rows[best_index])

        output_lines: list[str] = []
        for _, row in sorted(zip(row_centers, rows), key=lambda item: item[0]):
            row.sort(key=lambda token: token.left)
            line = " ".join(token.text.strip() for token in row if token.text.strip())
            if line:
                output_lines.append(line)
        return "\n".join(output_lines)

    @staticmethod
    def _paddle_item_to_token(
        box: Any, text: Any, confidence: Any
    ) -> OCRToken | None:
        if box is None:
            return None
        try:
            points = OCREngine._normalize_box(box)
            xs = [float(point[0]) for point in points]
            ys = [float(point[1]) for point in points]
            return OCRToken(
                text=str(text),
                confidence=float(confidence),
                left=min(xs),
                right=max(xs),
                top=min(ys),
                bottom=max(ys),
            )
        except (TypeError, ValueError, IndexError):
            return None

    @staticmethod
    def _normalize_box(box: Any) -> list[list[float]]:
        if hasattr(box, "tolist"):
            box = box.tolist()

        # rec_boxes puede venir como [x1, y1, x2, y2].
        if isinstance(box, (list, tuple)) and len(box) == 4 and all(
            isinstance(value, (int, float)) for value in box
        ):
            x1, y1, x2, y2 = box
            return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]

        # rec_polys viene como cuatro puntos.
        if isinstance(box, (list, tuple)) and len(box) >= 4:
            return [[float(point[0]), float(point[1])] for point in box]
        raise ValueError("Caja OCR inválida")

    @staticmethod
    def _easy_item_to_token(item: Any) -> OCRToken | None:
        try:
            box, text, confidence = item
            xs = [float(point[0]) for point in box]
            ys = [float(point[1]) for point in box]
            return OCRToken(
                text=str(text),
                confidence=float(confidence),
                left=min(xs),
                right=max(xs),
                top=min(ys),
                bottom=max(ys),
            )
        except (TypeError, ValueError, IndexError):
            return None
