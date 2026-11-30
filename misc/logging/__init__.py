import logging

logger = logging.getLogger("uvicorn.error")
levels = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "success": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
    "critical": logging.CRITICAL,
}


def log(message: str, level: str = "error") -> None:
    logger.log(levels.get(level, logging.ERROR), message)
