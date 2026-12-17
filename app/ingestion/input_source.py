from __future__ import annotations

from enum import Enum
from pathlib import Path


class Company(str, Enum):
    PROTECTA = "protecta"
    SANITAS = "sanitas"
    PACIFICO = "pacifico"
    RIMAC = "rimac"
    MAPFRE = "mapfre"
    LA_POSITIVA = "la_positiva"
    QUALITAS = "qualitas"

    @classmethod
    def parse(cls, value: "Company | str") -> "Company":
        if isinstance(value, cls):
            return value
        normalized = value.strip().lower().replace("í", "i")
        aliases = {
            "protecta": cls.PROTECTA,
            "sanitas": cls.SANITAS,
            "pacifico": cls.PACIFICO,
            "rimac": cls.RIMAC,
            "mapfre": cls.MAPFRE,
            "la_positiva": cls.LA_POSITIVA,
            "la positiva": cls.LA_POSITIVA,
            "positiva": cls.LA_POSITIVA,
            "qualitas": cls.QUALITAS,
            "quálitas": cls.QUALITAS,
        }
        try:
            return aliases[normalized]
        except KeyError as exc:
            supported = ", ".join(item.value for item in cls)
            raise ValueError(f"Compañía no soportada: {value!r}. Disponibles: {supported}") from exc


class InputType(str, Enum):
    TXT = "txt"
    IMAGE = "image"
    PDF_IMAGE = "pdf_image"

    @classmethod
    def parse(cls, value: "InputType | str") -> "InputType":
        if isinstance(value, cls):
            return value
        normalized = value.strip().lower()
        aliases = {
            "txt": cls.TXT,
            "text": cls.TXT,
            "texto": cls.TXT,
            "image": cls.IMAGE,
            "imagen": cls.IMAGE,
            "jpg": cls.IMAGE,
            "jpeg": cls.IMAGE,
            "png": cls.IMAGE,
            "pdf": cls.PDF_IMAGE,
            "pdf_image": cls.PDF_IMAGE,
            "pdf_escaneado": cls.PDF_IMAGE,
        }
        try:
            return aliases[normalized]
        except KeyError as exc:
            raise ValueError(f"Tipo de entrada no soportado: {value!r}") from exc


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
PDF_EXTENSIONS = {".pdf"}
TEXT_EXTENSIONS = {".txt"}


def infer_input_type(path: Path) -> InputType:
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return InputType.IMAGE
    if suffix in PDF_EXTENSIONS:
        return InputType.PDF_IMAGE
    if suffix in TEXT_EXTENSIONS:
        return InputType.TXT
    raise ValueError(f"Extensión no soportada: {suffix or '<sin extensión>'}")
