"""
Centralised logging configuration for LobbyTrace.
Import `log` from this module instead of using print().
"""
import logging
import os
import sys

_FMT_JSON = '{"time":"%(asctime)s","level":"%(levelname)s","name":"%(name)s","msg":%(message)s}'
_FMT_DEV  = "%(asctime)s  %(levelname)-8s  %(name)s — %(message)s"
_DATE_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _setup() -> logging.Logger:
    env = os.getenv("APP_ENV", "development").lower()
    fmt = _FMT_JSON if env == "production" else _FMT_DEV

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(fmt, datefmt=_DATE_FMT))

    root = logging.getLogger("lobbytrace")
    root.setLevel(logging.DEBUG if env != "production" else logging.INFO)
    if not root.handlers:
        root.addHandler(handler)

    # Quieten noisy third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    return root


log = _setup()
