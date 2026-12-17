from __future__ import annotations

from collections.abc import Callable

from .input_source import Company

OCRNormalizer = Callable[[str], str]


class CompanyOCRNormalizerRegistry:
    """Registro extensible de normalizadores OCR por compañía.

    El motor OCR es común. Cada compañía puede registrar únicamente la lógica
    necesaria para convertir su texto OCR al formato esperado por su extractor
    de texto existente.
    """

    def __init__(self) -> None:
        self._normalizers: dict[str, OCRNormalizer] = {}

    @staticmethod
    def _key(company: Company | str) -> str:
        return Company.parse(company).value

    def register(
        self,
        company: Company | str,
        normalizer: OCRNormalizer,
        *,
        replace: bool = False,
    ) -> None:
        key = self._key(company)
        if key in self._normalizers and not replace:
            raise ValueError(f"Ya existe un normalizador OCR para {key}")
        self._normalizers[key] = normalizer

    def normalize(self, company: Company | str, text: str) -> str:
        normalizer = self._normalizers.get(self._key(company))
        return normalizer(text) if normalizer else text

    def supported_companies(self) -> tuple[str, ...]:
        return tuple(sorted(self._normalizers))
