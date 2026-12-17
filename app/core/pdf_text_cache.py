from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from threading import RLock

from pypdf import PdfReader


_MAX_ENTRIES = 64   # Máximo de entradas/PDFs en caché por proceso OwO
_CACHE: "OrderedDict[tuple[str, int, int, str], str]" = OrderedDict()
_LOCK = RLock()


def _cache_key(path: Path, mode: str) -> tuple[str, int, int, str]:
    resolved = path.resolve()
    stat = resolved.stat()
    return (str(resolved), stat.st_mtime_ns, stat.st_size, mode)


def extract_pdf_text(path: str | Path, *, mode: str = "plain") -> str:
    """Extrae texto de un PDF con caché en memoria por archivo/versión.

    La caché dura únicamente durante el proceso actual y se invalida
    automáticamente si cambia el tamaño o la fecha de modificación del PDF.
    ``mode='plain'`` conserva exactamente la extracción tradicional de pypdf;
    ``mode='layout'`` usa layout cuando está disponible y cae al modo normal si
    esa variante no es compatible con el PDF o la versión instalada.
    """
    pdf_path = Path(path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"No existe el PDF: {pdf_path}")

    if mode not in {"plain", "layout"}:
        raise ValueError(f"Modo de extracción PDF no soportado: {mode}")

    key = _cache_key(pdf_path, mode)
    with _LOCK:
        cached = _CACHE.get(key)
        if cached is not None:
            _CACHE.move_to_end(key)
            return cached

    reader = PdfReader(str(pdf_path))
    pages: list[str] = []
    for page in reader.pages:
        if mode == "layout":
            try:
                text = page.extract_text(extraction_mode="layout") or ""
            except (TypeError, ValueError, NotImplementedError):
                text = page.extract_text() or ""
        else:
            text = page.extract_text() or ""
        if text:
            pages.append(text)

    result = "\n".join(pages)
    with _LOCK:
        _CACHE[key] = result
        _CACHE.move_to_end(key)
        while len(_CACHE) > _MAX_ENTRIES:
            _CACHE.popitem(last=False)
    return result


def clear_pdf_text_cache() -> None:
    """Vacía la caché del proceso; útil para mantenimiento o diagnósticos."""
    with _LOCK:
        _CACHE.clear()
