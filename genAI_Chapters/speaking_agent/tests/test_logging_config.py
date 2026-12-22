import logging

from core import logging_config


def test_http_client_loggers_are_quieted():
    logging_config.configure_logging()
    for name in ("httpx", "httpx2", "httpcore"):
        assert logging.getLogger(name).level == logging.WARNING