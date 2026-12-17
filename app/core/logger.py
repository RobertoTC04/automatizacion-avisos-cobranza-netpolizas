from loguru import logger
from app.core.paths import LOGS


logger.add(
    LOGS / "automatizacion.log",
    rotation="2 days",
    retention=0,
    encoding="utf-8",
)
