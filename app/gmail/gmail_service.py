from __future__ import annotations

from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.core.logger import logger


SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
]
# Se usa desde la cuenta de Tecnología gmail uu
TOKEN_PATH = Path("token.json")
CREDENTIALS_PATH = Path("credentials.json")


class GmailService:

    def __init__(self):
        self.service = None

    @staticmethod
    def _token_requires_reauthorization(error: Exception) -> bool:
        message = str(error).lower()

        recoverable_markers = (
            "invalid_scope",
            "invalid_grant",
            "unauthorized_client",
            "token has been expired or revoked",
            "bad request",
        )

        return any(marker in message for marker in recoverable_markers)

    @staticmethod
    def _delete_incompatible_token() -> None:
        if not TOKEN_PATH.exists():
            return

        try:
            TOKEN_PATH.unlink()
            logger.warning(
                "Token Gmail incompatible eliminado automáticamente: {}",
                TOKEN_PATH,
            )
        except OSError as exc:
            raise RuntimeError(
                f"No se pudo eliminar el token Gmail incompatible: {TOKEN_PATH}"
            ) from exc

    @staticmethod
    def _authorize_interactively() -> Credentials:
        if not CREDENTIALS_PATH.is_file():
            raise FileNotFoundError(
                "No se encontró credentials.json en la raíz del proyecto."
            )

        logger.warning(
            "Gmail requiere una nueva autorización. "
            "Se abrirá el navegador una sola vez."
        )

        flow = InstalledAppFlow.from_client_secrets_file(
            CREDENTIALS_PATH,
            SCOPES,
        )
        credentials = flow.run_local_server(
            port=0,
            prompt="consent",
            access_type="offline",
        )

        TOKEN_PATH.write_text(
            credentials.to_json(),
            encoding="utf-8",
        )

        logger.success("Nuevo token Gmail guardado correctamente.")
        return credentials

    @staticmethod
    def _load_saved_credentials() -> Credentials | None:
        if not TOKEN_PATH.is_file():
            return None

        try:
            return Credentials.from_authorized_user_file(
                TOKEN_PATH,
                SCOPES,
            )
        except (ValueError, OSError) as exc:
            logger.warning(
                "No se pudo leer el token Gmail guardado: {}",
                exc,
            )
            GmailService._delete_incompatible_token()
            return None

    def connect(self) -> None:
        credentials = self._load_saved_credentials()

        if credentials and not credentials.valid:
            if credentials.expired and credentials.refresh_token:
                try:
                    credentials.refresh(Request())
                    TOKEN_PATH.write_text(
                        credentials.to_json(),
                        encoding="utf-8",
                    )
                    logger.info(
                        "Token Gmail renovado automáticamente."
                    )
                except RefreshError as exc:
                    if not self._token_requires_reauthorization(exc):
                        raise

                    logger.warning(
                        "El token Gmail ya no es compatible con los permisos "
                        "actuales: {}",
                        exc,
                    )
                    self._delete_incompatible_token()
                    credentials = None
            else:
                credentials = None

        if credentials is None:
            credentials = self._authorize_interactively()

        self.service = build(
            "gmail",
            "v1",
            credentials=credentials,
            cache_discovery=False,
        )

        logger.success("Gmail API conectada correctamente.")

    def buscar_correos(self, texto: str):
        if self.service is None:
            self.connect()

        resultados = (
            self.service.users()
            .messages()
            .list(
                userId="me",
                q=texto,
            )
            .execute()
        )

        mensajes = resultados.get("messages", [])
        logger.info("Correos encontrados: {}", len(mensajes))
        return mensajes

    def obtener_correo(self, message_id: str):
        if self.service is None:
            self.connect()

        return (
            self.service.users()
            .messages()
            .get(
                userId="me",
                id=message_id,
            )
            .execute()
        )

    def marcar_como_leido(self, message_id: str) -> bool:
        """Marca únicamente el mensaje confirmado como leído.

        Si Gmail falla al modificar la etiqueta, no invalida la descarga del PDF.
        El workflow puede continuar y el error queda registrado en el log.
        """
        if self.service is None:
            self.connect()

        try:
            (
                self.service.users()
                .messages()
                .modify(
                    userId="me",
                    id=message_id,
                    body={
                        "removeLabelIds": ["UNREAD"],
                    },
                )
                .execute()
            )

            logger.success(
                "Correo Gmail marcado como leído. message_id={}",
                message_id,
            )
            return True

        except HttpError as exc:
            logger.warning(
                "El PDF fue procesado, pero no se pudo marcar el correo "
                "como leído. message_id={} error={}",
                message_id,
                exc,
            )
            return False

    @staticmethod
    def _normalizar_nombre_adjunto(filename: str) -> str:
        """Normaliza un nombre de adjunto para clasificarlo sin depender de espacios/guiones."""
        import unicodedata
        import re

        texto = unicodedata.normalize("NFKD", filename or "")
        texto = "".join(c for c in texto if not unicodedata.combining(c))
        return re.sub(r"[^A-Z0-9]+", "", texto.upper())

    def obtener_pdfs_candidatos(
        self,
        mensaje,
        aviso_limpio: str,
        aviso_original: str,
        prefijo: str,
    ):
        """Lista PDFs en orden de prioridad, sin asumir que el filename identifica el aviso.

        Prioridad:
        1. Filename contiene el aviso/prefijo histórico (PF-SCTR / AC-SCTR).
        2. Filename contiene "ComprobantePago" (con cualquier separación o sufijo).
        3. Cualquier otro PDF del mismo correo.

        La coincidencia definitiva se valida después contra el contenido del PDF.
        """
        partes = mensaje.get("payload", {}).get("parts", [])
        candidatos = []

        aviso_original_norm = self._normalizar_nombre_adjunto(aviso_original)
        aviso_limpio_norm = self._normalizar_nombre_adjunto(aviso_limpio)
        prefijo_norm = self._normalizar_nombre_adjunto(prefijo)

        for orden, parte in enumerate(self._iterar_partes(partes)):
            if parte.get("mimeType") != "application/pdf":
                continue

            attachment_id = parte.get("body", {}).get("attachmentId")
            if not attachment_id:
                continue

            filename = parte.get("filename", "") or "adjunto.pdf"
            nombre_norm = self._normalizar_nombre_adjunto(filename)

            contiene_aviso = bool(
                (aviso_original_norm and aviso_original_norm in nombre_norm)
                or (
                    prefijo_norm
                    and aviso_limpio_norm
                    and prefijo_norm + aviso_limpio_norm in nombre_norm
                )
            )

            if contiene_aviso:
                prioridad = 0
            elif "COMPROBANTEPAGO" in nombre_norm:
                prioridad = 1
            else:
                prioridad = 2

            candidatos.append(
                {
                    "attachment_id": attachment_id,
                    "filename": filename,
                    "prioridad": prioridad,
                    "orden": orden,
                }
            )

        candidatos.sort(key=lambda item: (item["prioridad"], item["orden"]))
        return candidatos

    def obtener_pdf_protecta(self, mensaje, aviso_original):
        """Compatibilidad: devuelve el primer candidato Protecta por prioridad."""
        import re
        match = re.search(r"AC\s*[- ]?\s*SCTR\s*[- ]?\s*(\d+)", aviso_original, re.IGNORECASE)
        aviso_limpio = match.group(1) if match else aviso_original
        candidatos = self.obtener_pdfs_candidatos(
            mensaje=mensaje,
            aviso_limpio=aviso_limpio,
            aviso_original=aviso_original,
            prefijo="AC-SCTR",
        )
        if not candidatos:
            return None
        primero = candidatos[0]
        return primero["attachment_id"], primero["filename"]

    def _iterar_partes(self, partes):
        """Recorre partes de un mensaje Gmail, incluyendo adjuntos anidados."""
        for parte in partes or []:
            yield parte

            subpartes = parte.get("parts", [])
            if subpartes:
                yield from self._iterar_partes(subpartes)

    def obtener_pdf_sanitas(
        self,
        mensaje,
        aviso_limpio: str,
        aviso_original: str | None = None,
    ):
        """Compatibilidad: devuelve el primer candidato Sanitas por prioridad."""
        original = aviso_original or f"PF-SCTR-{aviso_limpio}"
        candidatos = self.obtener_pdfs_candidatos(
            mensaje=mensaje,
            aviso_limpio=aviso_limpio,
            aviso_original=original,
            prefijo="PF-SCTR",
        )
        if not candidatos:
            return None
        primero = candidatos[0]
        return primero["attachment_id"], primero["filename"]

