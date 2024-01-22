"""Logging configuration and metrics behavior."""

import pytest

from hoofline.errors import ValidationError
from hoofline.metrics import Metrics
from hoofline.observability import bind_context, clear_context, configure_logging, log_event


def test_configure_logging_accepts_levels_and_rejects_unknown() -> None:
    configure_logging("DEBUG")
    configure_logging("info")
    with pytest.raises(ValueError, match="unknown log level"):
        configure_logging("chatty")


def test_log_event_and_context(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    bind_context(actor="sam", command="init")
    try:
        log_event("yard_initialized", database="yard.db")
    finally:
        clear_context()
    err = capsys.readouterr().err
    assert "yard_initialized" in err
    assert '"actor": "sam"' in err
    with pytest.raises(ValueError, match="unknown log level"):
        log_event("x", level="shout")


def test_metrics_counters_and_durations() -> None:
    metrics = Metrics()
    assert metrics.increment("commands") == 1
    assert metrics.increment("commands", 2) == 3
    metrics.observe_ms("init", 12.5)
    with metrics.timed("health"):
        pass
    snap = metrics.snapshot()
    assert snap["counters"] == {"commands": 3}
    durations = snap["durations"]
    assert isinstance(durations, dict)
    assert durations["init"]["count"] == 1
    assert "commands 3" in metrics.render_text()
    assert "init_ms_total 12.5" in metrics.render_text()


def test_metrics_reject_bad_input() -> None:
    metrics = Metrics()
    with pytest.raises(ValidationError):
        metrics.increment("  ")
    with pytest.raises(ValidationError):
        metrics.increment("x", 0)
    with pytest.raises(ValidationError):
        metrics.observe_ms("x", -1)
