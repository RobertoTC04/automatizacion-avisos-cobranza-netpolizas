from __future__ import annotations

from pathlib import Path

from app.core.file_cleanup import (
    limpiar_archivos_antiguos_por_patrones,
    limpiar_cache_generada_antigua,
)


class FileRetentionService:
    """Limpieza global de archivos generados, nunca de plantillas o entradas base."""

    def __init__(self, retention_days: int = 2) -> None:
        self.retention_days = retention_days

    def cleanup(self) -> list[Path]:
        deleted = limpiar_cache_generada_antigua(
            dias_antiguedad=self.retention_days
        )

        for folder, patterns in (
            ("data/uploads", ["*"]),
            ("data/input/generated", ["*.txt"]),
        ):
            deleted.extend(
                limpiar_archivos_antiguos_por_patrones(
                    folder,
                    patterns,
                    dias_antiguedad=self.retention_days,
                )
            )

        return deleted
