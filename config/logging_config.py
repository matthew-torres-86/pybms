import logging
import os
import sys
import time


def _setup_logging() -> None:
    log_level = os.environ.get("LOG_LEVEL", "INFO")
    log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    logging.basicConfig(stream=sys.stdout, level=log_level, format=log_format)
    logging.getLogger("gql.transport.requests").setLevel(logging.WARNING)
    logging.Formatter.converter = time.gmtime
    logging.Formatter.default_msec_format = "%s.%03d"


_setup_logging()


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
