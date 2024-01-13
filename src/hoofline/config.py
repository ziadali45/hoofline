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
        except ValidationError as exc:
            raise ConfigError(exc.message, detail=exc.detail) from None
        if str(self.db_path).strip() in ("", "."):
            raise ConfigError("database path must not be blank")


def _clean(value: str | None) -> str | None:
    """Strip an env value; treat blank as absent only when unset-like."""
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _parse_int(name: str, raw: str) -> int:
    try:
        return int(raw, 10)
    except ValueError:
        raise ConfigError(f"{name} must be an integer", detail=raw) from None


def from_env(
    env: dict[str, str] | None = None,
    *,
    db_override: str | None = None,
) -> Config:
    """Build :class:`Config` from ``env`` (defaults to ``os.environ``).

    ``db_override`` (the CLI ``--db`` flag) wins over ``HOOFLINE_DB``.
    A present-but-blank variable is an error, never a silent default.
    """
    source = dict(os.environ) if env is None else env
    for name in (ENV_DB, ENV_LOG_LEVEL, ENV_BUSY_TIMEOUT_MS, ENV_YARD_NAME):
        if name in source and not source[name].strip():
            raise ConfigError(f"{name} is set but blank")
    db_raw = _clean(db_override) or _clean(source.get(ENV_DB))
    if db_raw is None:
        raise ConfigError(
            "no database configured",
            detail=f"pass --db or set {ENV_DB}",
        )
    timeout_raw = _clean(source.get(ENV_BUSY_TIMEOUT_MS))
    return Config(
        db_path=Path(db_raw).expanduser(),
        log_level=(_clean(source.get(ENV_LOG_LEVEL)) or "INFO").upper(),
        busy_timeout_ms=(
            _parse_int(ENV_BUSY_TIMEOUT_MS, timeout_raw)
            if timeout_raw is not None
            else DEFAULT_BUSY_TIMEOUT_MS
        ),
        yard_name=_clean(source.get(ENV_YARD_NAME)) or "Hoofline Yard",
    )
