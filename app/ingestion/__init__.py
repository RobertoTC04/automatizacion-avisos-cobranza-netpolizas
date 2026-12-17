"""Entrada única para TXT, imagen y PDF escaneado."""

from .company_registry import CompanyExtractorRegistry, build_default_registry
from .facade import InputFacade
from .input_source import Company, InputType
from .models import IngestionResult
from .normalizer_registry import CompanyOCRNormalizerRegistry
from .service import IngestionService

__all__ = [
    "Company",
    "InputType",
    "IngestionResult",
    "CompanyExtractorRegistry",
    "CompanyOCRNormalizerRegistry",
    "build_default_registry",
    "IngestionService",
    "InputFacade",
]
