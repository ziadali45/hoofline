"""Error tracking: off without DSN, PII scrubbed, loud when broken."""

import json
from pathlib import Path

import pytest

from hoofline import error_tracking
from hoofline.cli import main
from hoofline.config import from_env
from hoofline.errors import ConfigError
from hoofline.metrics import render_prometheus


def test_no_dsn_is_noop() -> None:
    assert error_tracking.init_error_tracking(None) is False
    assert error_tracking.init_error_tracking("  ") is False
    assert error_tracking.is_enabled() is False
    assert error_tracking.capture_exception(RuntimeError("boom")) is False


def test_scrub_event_removes_pii() -> None:
    event = {
        "message": "failed for sam@example.com",
        "user": {"email": "sam@example.com"},
        "extra": {"owner_email": "a@b.co", "phone": "+20100", "box_id": 3},
        "breadcrumbs": [{"data": {"display_name": "Sam Reed", "status": "active"}}],
    }
    scrubbed = error_tracking.scrub_event(event)
    assert scrubbed["message"] == "failed for [scrubbed]"
    assert scrubbed["user"] == "[scrubbed]"
    assert scrubbed["extra"] == {"owner_email": "[scrubbed]", "phone": "[scrubbed]", "box_id": 3}
    assert scrubbed["breadcrumbs"][0]["data"] == {"display_name": "[scrubbed]", "status": "active"}


def test_dsn_without_sdk_is_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(name: str) -> object:
        raise ImportError(name)

    monkeypatch.setattr(error_tracking.importlib, "import_module", missing)
    with pytest.raises(ConfigError, match="sentry-sdk is not installed"):
        error_tracking.init_error_tracking("https://key@example.invalid/1")


def test_config_reads_optional_dsn() -> None:
    base = {"HOOFLINE_DB": "yard.db"}
    assert from_env(base).sentry_dsn is None
    assert from_env({**base, "HOOFLINE_SENTRY_DSN": "  "}).sentry_dsn is None
    assert (
        from_env({**base, "HOOFLINE_SENTRY_DSN": " https://k@h/1 "}).sentry_dsn == "https://k@h/1"
    )


def test_render_prometheus_sanitizes_names() -> None:
    text = render_prometheus({"yard boxes-total": 3, "horses_resident": 2})
    assert "# TYPE hoofline_horses_resident gauge\nhoofline_horses_resident 2\n" in text
    assert "hoofline_yard_boxes_total 3\n" in text
    assert render_prometheus({}) == ""


def test_metrics_command_text_and_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    assert main(["--db", db, "init", "--actor", "jo"]) == 0
    capsys.readouterr()
    assert main(["--db", db, "metrics"]) == 0
    text = capsys.readouterr().out
    assert "# TYPE hoofline_stock_items_total gauge" in text
    assert "hoofline_stock_items_total 0" in text
    assert main(["--db", db, "--json", "metrics"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["counters"]["stock_items_total"] == 0
