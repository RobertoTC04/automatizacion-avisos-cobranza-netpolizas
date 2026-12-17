"""Omitir avisos que ya están registrados en NetPolizas, antes de Gmail y la trama.

Todos los workflows masivos usan el mismo paso: entrar a NetPolizas, buscar cada
aviso por "Aviso de Cobranza" y, si ya existe, no volver a buscarlo en Gmail, ni
cargarlo en la Trama Primas, ni subirle PDF. Se informa como "YA_REGISTRADO".
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.core.logger import logger


MENSAJE_YA_REGISTRADO = "El aviso ya estaba registrado en NetPolizas; se omitió y no se volvió a cargar."


def omitir_avisos_ya_registrados(
    page,
    registros: list[Any],
    *,
    buscar_aviso: Callable[[Any, str, Any], bool],
    crear_resultado: Callable[..., Any],
    clave_busqueda: Callable[[Any], str] = lambda registro: registro.aviso_limpio,
    compania: str = "",
) -> tuple[list[Any], list[Any]]:
    """Devuelve (registros pendientes, resultados de los ya registrados)."""
    existentes: set[int] = set()

    for index, registro in enumerate(registros, start=1):
        aviso = clave_busqueda(registro)
        # Reintento (PDFs subidos a mano, clientes ya creados): este aviso ya se
        # revisó en la ejecución anterior y no estaba registrado.
        if getattr(registro, "verificado_no_registrado", False):
            logger.info(f"[{index}/{len(registros)}] Aviso {compania} {aviso}: ya se revisó antes, no se vuelve a buscar.")
            continue
        logger.info(f"[{index}/{len(registros)}] Verificando si el aviso {compania} {aviso} ya está registrado...")
        try:
            # El registro hace de "datos": aporta la póliza/compañía que tenga para desambiguar.
            existe = buscar_aviso(page, aviso, registro)
        except Exception as error:
            # Ante la duda (varias pólizas posibles, etc.) se procesa como siempre.
            logger.warning(
                "No se pudo confirmar si el aviso {} ya existe ({}); se procesará normalmente.",
                aviso,
                error,
            )
            existe = False
        if existe:
            existentes.add(id(registro))

    # Una Nota de Crédito pendiente reutiliza el PDF de su aviso positivo: si el
    # positivo ya está registrado pero la NC no, el positivo se conserva.
    for registro in registros:
        relacionado = getattr(registro, "aviso_relacionado", None)
        if getattr(registro, "es_nota_credito", False) and relacionado and id(registro) not in existentes:
            for base in registros:
                if getattr(base, "aviso_limpio", None) == relacionado:
                    existentes.discard(id(base))

    pendientes = [registro for registro in registros if id(registro) not in existentes]
    for registro in pendientes:
        try:
            registro.verificado_no_registrado = True
        except AttributeError:
            pass
    resultados = []
    for registro in registros:
        if id(registro) not in existentes:
            continue
        logger.success("Aviso {} {} ya registrado en NetPolizas: se omite.", compania, clave_busqueda(registro))
        resultados.append(
            crear_resultado(
                registro=registro,
                success=True,
                status="YA_REGISTRADO",
                message=MENSAJE_YA_REGISTRADO,
                poliza_certf=getattr(registro, "poliza_certf", None),
                cliente_existe=True,
                poliza_existe=True,
            )
        )
    return pendientes, resultados
