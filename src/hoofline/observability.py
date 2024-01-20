"""Structured logging: JSON lines to stderr, never to stdout.

Stdout belongs to command output (human text or ``--json`` data), so
logs go to stderr where operators can capture them separately. Every
line carries timestamp, level, event, and any bound context such as
actor or command name.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

_configured = False


def configure_logging(level: str = "INFO") -> None:
    """Configure structlog once; later calls only adjust the level."""
    global _configured
    numeric = getattr(logging, level.upper(), None)
    if not isinstance(numeric, int):
        raise ValueError(f"unknown log level: {level}")
    logging.basicConfig(level=numeric, stream=sys.stderr, format="%(message)s")
    if _configured:
        logging.getLogger().setLevel(numeric)
        return
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )
    _configured = True


def get_logger(name: str = "hoofline") -> Any:
    """Return a bound structlog logger for ``name``."""
    return structlog.get_logger(name)
