"""Runtime configuration from the environment.

Configuration is explicit: every variable is named ``HOOFLINE_*``,
unknown values fail with :class:`ConfigError`, and nothing falls back
to a guessed default when a variable is present but invalid. Absent
variables use the documented defaults below.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from hoofline.errors import ConfigError

ENV_DB = "HOOFLINE_DB"
ENV_LOG_LEVEL = "HOOFLINE_LOG_LEVEL"
ENV_BUSY_TIMEOUT_MS = "HOOFLINE_BUSY_TIMEOUT_MS"
ENV_YARD_NAME = "HOOFLINE_YARD_NAME"

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
DEFAULT_BUSY_TIMEOUT_MS = 5000
MIN_BUSY_TIMEOUT_MS = 100
MAX_BUSY_TIMEOUT_MS = 60000


@dataclass(frozen=True)
class Config:
    """Resolved, validated runtime configuration."""

    db_path: Path
    log_level: str = "INFO"
    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS
    yard_name: str = "Hoofline Yard"

    def __post_init__(self) -> None:
        if self.log_level not in LOG_LEVELS:
            raise ConfigError(f"log level must be one of {LOG_LEVELS}", detail=self.log_level)
        if not MIN_BUSY_TIMEOUT_MS <= self.busy_timeout_ms <= MAX_BUSY_TIMEOUT_MS:
            raise ConfigError(
                "busy timeout out of range",
                detail=f"{self.busy_timeout_ms} not in "
                f"[{MIN_BUSY_TIMEOUT_MS}, {MAX_BUSY_TIMEOUT_MS}]",
            )
        if not self.yard_name.strip():
            raise ConfigError("yard name must not be blank")
        if str(self.db_path).strip() in ("", "."):
            raise ConfigError("database path must not be blank")
