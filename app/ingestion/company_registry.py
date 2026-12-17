from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .exceptions import ExtractorNotRegisteredError
from .input_source import Company

from app.extractors.mapfre_text_extractor import (
    extraer_registros_mapfre_desde_texto,
)

Extractor = Callable[[str], list[Any]]


class CompanyExtractorRegistry:
    """Registro extensible de extractores de texto por compañía."""

    def __init__(self) -> None:
        self._extractors: dict[str, Extractor] = {}

    @staticmethod
    def _key(company: Company | str) -> str:
        if isinstance(company, Company):
            return company.value
        return company.strip().lower().replace("í", "i")

    def register(self, company: Company | str, extractor: Extractor, *, replace: bool = False) -> None:
        key = self._key(company)
        if key in self._extractors and not replace:
            raise ValueError(f"Ya existe un extractor registrado para {key}")
        self._extractors[key] = extractor

    def extract(self, company: Company | str, text: str) -> list[Any]:
        key = self._key(company)
        try:
            extractor = self._extractors[key]
        except KeyError as exc:
            raise ExtractorNotRegisteredError(f"No hay extractor registrado para {key}") from exc
        return extractor(text)

    def supported_companies(self) -> tuple[str, ...]:
        return tuple(sorted(self._extractors))


def build_default_registry() -> CompanyExtractorRegistry:
    # Imports locales para no cargar todos los modelos hasta que se construya el registro.
    from app.extractors.pacifico_text_extractor import extraer_registros_pacifico_desde_texto
    # SCTR (sin cambios) + Vida Ley Trabajadores + SOAT.
    from app.extractors.protecta_vida_ley_text_extractor import extraer_registros_protecta_todos
    from app.extractors.rimac_text_extractor import extraer_registros_rimac_desde_texto
    # SCTR Salud (sin cambios) + Potestativo Familiar / Plan Regular.
    from app.extractors.sanitas_eps_text_extractor import extraer_registros_sanitas_todos
    from app.extractors.la_positiva_text_extractor import extraer_registros_la_positiva_desde_texto
    from app.extractors.qualitas_text_extractor import extraer_registros_qualitas_desde_texto

    registry = CompanyExtractorRegistry()
    registry.register(Company.PROTECTA, extraer_registros_protecta_todos)
    registry.register(Company.SANITAS, extraer_registros_sanitas_todos)
    registry.register(Company.PACIFICO, extraer_registros_pacifico_desde_texto)
    registry.register(Company.RIMAC, extraer_registros_rimac_desde_texto)
    registry.register(Company.MAPFRE, extraer_registros_mapfre_desde_texto)
    registry.register(Company.LA_POSITIVA, extraer_registros_la_positiva_desde_texto)
    registry.register(Company.QUALITAS, extraer_registros_qualitas_desde_texto)
    return registry
