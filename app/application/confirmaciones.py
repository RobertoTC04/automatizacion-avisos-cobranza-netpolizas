"""Pausas de confirmación dentro de una ejecución.

Un workflow que corre en el hilo de la ejecución puede detenerse a pedirle al
usuario un dato que el PDF no trae (por ejemplo el producto de Vida Ley). La
pantalla muestra la pregunta, el usuario confirma y el workflow continúa.

Si la ejecución no viene de la pantalla (no hay nadie a quien preguntar),
``solicitar_confirmacion`` devuelve ``None`` y el workflow sigue sin ese dato.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from app.core.logger import logger


ESPERA_MAXIMA_SEGUNDOS = 30 * 60


@dataclass
class _Pendiente:
    pregunta: dict[str, Any]
    evento: threading.Event = field(default_factory=threading.Event)
    respuesta: dict[str, Any] | None = None


_lock = threading.Lock()
_pendientes: dict[str, _Pendiente] = {}
_contexto = threading.local()


class contexto_ejecucion:
    """Marca el hilo actual como la ejecución ``job_id`` de la pantalla.

    ``al_cambiar(pregunta | None)`` se llama al empezar y al terminar la espera,
    para que la pantalla sepa que hay una pregunta pendiente.
    """

    def __init__(self, job_id: str, al_cambiar: Callable[[dict | None], None]):
        self.job_id = job_id
        self.al_cambiar = al_cambiar

    def __enter__(self):
        _contexto.job_id = self.job_id
        _contexto.al_cambiar = self.al_cambiar
        return self

    def __exit__(self, *exc):
        _contexto.job_id = None
        _contexto.al_cambiar = None
        with _lock:
            pendiente = _pendientes.pop(self.job_id, None)
        if pendiente:
            pendiente.evento.set()
        return False


def hay_pantalla() -> bool:
    """True si la ejecución viene de la pantalla (hay a quién preguntar)."""
    return bool(getattr(_contexto, "job_id", None))


def solicitar_confirmacion(
    pregunta: dict[str, Any],
    espera_maxima: float = ESPERA_MAXIMA_SEGUNDOS,
) -> dict[str, Any] | None:
    """Detiene el workflow hasta que el usuario confirme. Devuelve sus respuestas."""
    job_id = getattr(_contexto, "job_id", None)
    al_cambiar = getattr(_contexto, "al_cambiar", None)
    if not job_id or not pregunta:
        return None

    pendiente = _Pendiente(pregunta=pregunta)
    with _lock:
        _pendientes[job_id] = pendiente
    if al_cambiar:
        al_cambiar(pregunta)

    logger.info("Esperando confirmación del usuario en la pantalla...")
    confirmado = pendiente.evento.wait(espera_maxima)

    with _lock:
        _pendientes.pop(job_id, None)
    if al_cambiar:
        al_cambiar(None)

    if not confirmado or pendiente.respuesta is None:
        logger.warning("No se recibió confirmación a tiempo. Se continúa sin esos datos.")
        return None
    logger.success("Confirmación recibida. Continuando.")
    return pendiente.respuesta


def responder(job_id: str, respuesta: dict[str, Any]) -> bool:
    """Entrega la respuesta del usuario. False si no había nada pendiente."""
    with _lock:
        pendiente = _pendientes.get(job_id)
    if pendiente is None:
        return False
    pendiente.respuesta = respuesta
    pendiente.evento.set()
    return True
