from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Iterable


DEFAULT_RETENTION_DAYS = 2


def _edad_en_dias_calendario(archivo: Path) -> int:
    fecha_archivo = datetime.fromtimestamp(archivo.stat().st_mtime).date()
    return (date.today() - fecha_archivo).days


def limpiar_archivos_antiguos_por_patrones(
    carpeta: str | Path,
    patrones: Iterable[str],
    dias_antiguedad: int = DEFAULT_RETENTION_DAYS,
) -> list[Path]:
    carpeta = Path(carpeta)

    if not carpeta.exists():
        return []

    archivos: list[Path] = []
    for patron in patrones:
        archivos.extend(path for path in carpeta.glob(patron) if path.is_file())

    eliminados: list[Path] = []

    for archivo in sorted(set(archivos)):
        try:
            if _edad_en_dias_calendario(archivo) < dias_antiguedad:
                continue

            archivo.unlink()
            eliminados.append(archivo)
        except FileNotFoundError:
            continue

    return eliminados


def limpiar_cache_generada_antigua(
    dias_antiguedad: int = DEFAULT_RETENTION_DAYS,
    downloads_dir: str | Path = "data/downloads",
    output_dir: str | Path = "data/output",
    reportes_dir: str | Path = "data/output/reportes",
) -> list[Path]:
    eliminados: list[Path] = []

    eliminados.extend(
        limpiar_archivos_antiguos_por_patrones(
            downloads_dir,
            ["*.pdf"],
            dias_antiguedad=dias_antiguedad,
        )
    )
    eliminados.extend(
        limpiar_archivos_antiguos_por_patrones(
            output_dir,
            ["*_trama_generada_*.xlsx"],
            dias_antiguedad=dias_antiguedad,
        )
    )
    eliminados.extend(
        limpiar_archivos_antiguos_por_patrones(
            reportes_dir,
            [
                "reporte_*_batch_*.txt",
                "*.xlsx",
            ],
            dias_antiguedad=dias_antiguedad,
        )
    )

    return eliminados


def limpiar_archivos_por_patrones(
    carpeta: str | Path,
    patrones: Iterable[str],
    conservar_ultimos: int = 0,
) -> list[Path]:
    return limpiar_archivos_antiguos_por_patrones(
        carpeta=carpeta,
        patrones=patrones,
        dias_antiguedad=DEFAULT_RETENTION_DAYS,
    )


def imprimir_limpieza_archivos(
    titulo: str,
    eliminados: list[Path],
    dias_antiguedad: int = DEFAULT_RETENTION_DAYS,
) -> None:
    print(f"\n========== {titulo} ==========")

    if not eliminados:
        print(
            f"No hay archivos locales con al menos "
            f"{dias_antiguedad} día(s) calendario para limpiar."
        )
        return

    print(
        f"Archivos eliminados por tener al menos "
        f"{dias_antiguedad} día(s) calendario: {len(eliminados)}"
    )
    for archivo in eliminados:
        print(f"- {archivo}")
