class IngestionError(RuntimeError):
    """Error base de la capa de ingesta."""


class OCRDependencyError(IngestionError):
    """Falta una dependencia requerida para OCR."""


class OCRProcessingError(IngestionError):
    """El motor OCR no pudo procesar el archivo."""


class ExtractorNotRegisteredError(IngestionError):
    """No existe un extractor registrado para la compañía."""
