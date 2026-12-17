"""Elegir en pantalla el ramo o el producto de una póliza nueva.

Se usa cuando hay que crear la póliza y el automatizador no sabe el ramo o el
producto (ej. Pacífico VM12 sin PDF). Con el formulario Añadir Póliza abierto
se leen las opciones que ofrece NetPolizas y se pausa para que el usuario elija.
Si la ejecución no viene de la pantalla, no se pregunta (devuelve None).
"""

from app.application.confirmaciones import hay_pantalla, solicitar_confirmacion
from app.core.logger import logger


def opciones_select(page, select_id: str) -> list[str]:
    """Textos de las opciones de un select de NetPolizas (sin la opción vacía)."""
    for _ in range(10):
        opciones = page.evaluate(
            """(id) => [...document.querySelectorAll(`#${id} option`)]
                .filter(o => o.value && o.value.trim() !== '')
                .map(o => o.text.trim())
                .filter(Boolean)""",
            select_id,
        )
        if opciones:
            return list(dict.fromkeys(opciones))
        page.wait_for_timeout(500)
    return []


def pedir_ramo_o_producto(
    page,
    *,
    campo: str,
    aviso: str,
    poliza: str,
    cliente: str | None,
    compania: str,
    ramo: str | None,
    pista: str | None = None,
) -> str | None:
    """Pausa para elegir el ramo (campo="ramo") o el producto (campo="producto")."""
    if not hay_pantalla():
        return None

    select_id = "ramos_id" if campo == "ramo" else "ramos_productos_id"
    opciones = opciones_select(page, select_id)
    if not opciones:
        logger.warning("No se pudo leer la lista de {} de NetPolizas.", campo)
        return None

    mensajes = [f"La liquidación dice: {pista}."] if pista else []
    if campo == "ramo":
        mensajes.append("Después de elegir el ramo se te pedirá el producto, si hace falta.")

    respuesta = solicitar_confirmacion({
        "tipo": f"elegir_{campo}",
        "elegir": campo,
        "titulo": f"Elige el {campo} de la póliza nueva {poliza}",
        "descripcion": (
            "Esta póliza no existe en NetPolizas y se va a crear, pero no se sabe su "
            f"{campo}. Elígelo de la lista de NetPolizas."
        ),
        "mensajes": mensajes,
        "opciones_compania": [compania],
        "opciones_ramo": opciones if campo == "ramo" else [],
        "opciones_producto": opciones if campo == "producto" else [],
        "items": [{
            "aviso": aviso,
            "poliza": poliza,
            "cliente": cliente,
            "compania": compania,
            "compania_origen": "Liquidación",
            "ramo": ramo,
            "producto": None,
        }],
    })
    if respuesta is None:
        logger.warning("Póliza {}: no se eligió el {}; no se crea.", poliza, campo)
        return None

    elegido = ((respuesta.get("items") or {}).get(aviso) or {}).get(campo)
    if elegido:
        logger.info("Póliza {}: {} elegido por el usuario: {}", poliza, campo, elegido)
    return elegido or None
