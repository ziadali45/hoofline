"""Configuration parsing: defaults, overrides, loud failures."""

from pathlib import Path

import pytest

from hoofline.config import Config, from_env
from hoofline.errors import ConfigError


def test_from_env_defaults() -> None:
    cfg = from_env({"HOOFLINE_DB": "/tmp/yard.db"})
    assert cfg.db_path == Path("/tmp/yard.db")
    assert cfg.log_level == "INFO"
    assert cfg.busy_timeout_ms == 5000
    assert cfg.yard_name == "Hoofline Yard"


def test_from_env_full_and_override_wins() -> None:
    env = {
        "HOOFLINE_DB": "/tmp/a.db",
        "HOOFLINE_LOG_LEVEL": "debug",
        "HOOFLINE_BUSY_TIMEOUT_MS": "2500",
        "HOOFLINE_YARD_NAME": " Willow Creek ",
    }
    cfg = from_env(env, db_override="/tmp/b.db")
    assert cfg.db_path == Path("/tmp/b.db")
    assert cfg.log_level == "DEBUG"
    assert cfg.busy_timeout_ms == 2500
    assert cfg.yard_name == "Willow Creek"


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"HOOFLINE_DB": "  "},
        {"HOOFLINE_DB": "x.db", "HOOFLINE_LOG_LEVEL": "chatty"},
        {"HOOFLINE_DB": "x.db", "HOOFLINE_BUSY_TIMEOUT_MS": "soon"},
        {"HOOFLINE_DB": "x.db", "HOOFLINE_BUSY_TIMEOUT_MS": "50"},
        {"HOOFLINE_DB": "x.db", "HOOFLINE_BUSY_TIMEOUT_MS": "999999"},
        {"HOOFLINE_DB": "x.db", "HOOFLINE_YARD_NAME": ""},
    ],
)
def test_invalid_env_rejected(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        from_env(env)


def test_config_dataclass_validates_directly() -> None:
    with pytest.raises(ConfigError):
        Config(db_path=Path("x.db"), yard_name=" ")
    with pytest.raises(ConfigError):
        Config(db_path=Path("."))
