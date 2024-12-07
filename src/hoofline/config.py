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

from hoofline.errors import ConfigError, ValidationError
from hoofline.validation import require_choice, require_int, require_text

ENV_DB = "HOOFLINE_DB"
ENV_LOG_LEVEL = "HOOFLINE_LOG_LEVEL"
ENV_BUSY_TIMEOUT_MS = "HOOFLINE_BUSY_TIMEOUT_MS"
ENV_YARD_NAME = "HOOFLINE_YARD_NAME"
ENV_SENTRY_DSN = "HOOFLINE_SENTRY_DSN"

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
    sentry_dsn: str | None = None

    def __post_init__(self) -> None:
        try:
            object.__setattr__(
                self, "log_level", require_choice(self.log_level, "log level", LOG_LEVELS)
            )
            require_int(
                self.busy_timeout_ms,
                "busy timeout",
                minimum=MIN_BUSY_TIMEOUT_MS,
                maximum=MAX_BUSY_TIMEOUT_MS,
            )
            object.__setattr__(self, "yard_name", require_text(self.yard_name, "yard name"))
            if self.sentry_dsn is not None:
                object.__setattr__(self, "sentry_dsn", require_text(self.sentry_dsn, "sentry dsn"))
        except ValidationError as exc:
            raise ConfigError(exc.message, detail=exc.detail) from None
        if str(self.db_path).strip() in ("", "."):
            raise ConfigError("database path must not be blank")


_ENV_NAMES = (ENV_DB, ENV_LOG_LEVEL, ENV_BUSY_TIMEOUT_MS, ENV_YARD_NAME, ENV_SENTRY_DSN)


def _values(source: dict[str, str]) -> dict[str, str]:
    """Stripped values for known names; present-but-blank is an error.

    The one exception is the optional Sentry DSN: blank means the
    operator copied ``.env.example`` and left tracking off.
    """
    values: dict[str, str] = {}
    for name in _ENV_NAMES:
        if name in source:
            if not source[name].strip():
                if name == ENV_SENTRY_DSN:
                    continue
                raise ConfigError(f"{name} is set but blank")
            values[name] = source[name].strip()
    return values


def from_env(
    env: dict[str, str] | None = None,
    *,
    db_override: str | None = None,
) -> Config:
    """Build :class:`Config` from ``env`` (defaults to ``os.environ``).

    ``db_override`` (the CLI ``--db`` flag) wins over ``HOOFLINE_DB``.
    A present-but-blank variable is an error, never a silent default.
    """
    values = _values(dict(os.environ) if env is None else env)
    db_raw = (db_override or "").strip() or values.get(ENV_DB)
    if not db_raw:
        raise ConfigError("no database configured", detail=f"pass --db or set {ENV_DB}")
    timeout_raw = values.get(ENV_BUSY_TIMEOUT_MS)
    try:
        timeout = int(timeout_raw, 10) if timeout_raw else DEFAULT_BUSY_TIMEOUT_MS
    except ValueError:
        raise ConfigError(f"{ENV_BUSY_TIMEOUT_MS} must be an integer", detail=timeout_raw) from None
    return Config(
        db_path=Path(db_raw).expanduser(),
        log_level=values.get(ENV_LOG_LEVEL, "INFO").upper(),
        busy_timeout_ms=timeout,
        yard_name=values.get(ENV_YARD_NAME, "Hoofline Yard"),
        sentry_dsn=values.get(ENV_SENTRY_DSN),
    )
