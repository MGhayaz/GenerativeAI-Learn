from core.config import settings
import logging
_NOISY_LOGGERS = ("httpx", "httpx2", "httpcore")


def configure_logging() -> None:
    logging.basicConfig(
        level=settings.log_level,
        format=(
            "%(asctime)s | "
            "%(levelname)s | "
            "%(name)s | "
            "%(message)s"
        ),
    )
    for name in _NOISY_LOGGERS:  # har HTTP request ki INFO line hatao
        logging.getLogger(name).setLevel(logging.WARNING)