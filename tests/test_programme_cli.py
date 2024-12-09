"""Vacc/worm and health-record CLI commands."""

from __future__ import annotations

import pytest
from test_health_cli import db, run

from hoofline.cli import main

__all__ = ["db"]


def test_vacc_and_worm_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    programme = run(
        db,
        capsys,
        "vacc",
        "programme",
        "set",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--vaccine",
        "flu",
        "--interval-days",
        "365",
        "--last-on",
        "2025-03-01",
    )
    assert programme["next_due_on"] == "2026-03-01"
    recorded = run(
        db,
        capsys,
        "vacc",
        "record",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--vaccine",
        "flu",
        "--given-on",
        "2026-03-01",
        "--batch",
        "B-1",
        "--given-by",
        "Dr Vera",
    )
    assert recorded["programme"]["next_due_on"] == "2027-03-01"  # type: ignore[index]
    run(
        db,
        capsys,
        "worm",
        "programme",
        "set",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--product",
        "ivermectin",
        "--interval-days",
        "84",
        "--last-on",
        "2026-01-01",
    )
    wormed = run(
        db,
        capsys,
        "worm",
        "record",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--product",
        "ivermectin",
        "--given-on",
        "2026-03-26",
        "--dose-mg",
        "6000",
        "--weight-kg-x10",
        "5000",
    )
    assert wormed["record"]["dose_mg_per_kg_x100"] == 1200  # type: ignore[index]
    due = run(db, capsys, "worm", "due", "--today", "2026-06-10", "--window-days", "14")
    assert due["total"] == 1 and due["today"] == "2026-06-10"
    assert run(db, capsys, "vacc", "records", "--horse-id", "7")["total"] == 1
    assert run(db, capsys, "worm", "programme", "list")["total"] == 1
    archived = run(
        db,
        capsys,
        "worm",
        "programme",
        "archive",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--product",
        "ivermectin",
    )
    assert archived["status"] == "archived"


def test_health_records_cli_and_bare_health(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    event = run(
        db,
        capsys,
        "health",
        "event",
        "add",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--kind",
        "injury",
        "--detail",
        "cut",
        "--severity",
        "3",
        "--at",
        "2026-03-01T08:00:00Z",
    )
    assert event["severity"] == 3
    assert run(db, capsys, "health", "event", "list", "--horse-id", "7")["total"] == 1
    run(
        db,
        capsys,
        "vacc",
        "programme",
        "set",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--vaccine",
        "flu",
        "--interval-days",
        "365",
        "--last-on",
        "2025-03-05",
    )
    due = run(db, capsys, "health", "due", "--today", "2026-03-01", "--window-days", "14")
    assert due["total"] == 1
    metrics = run(db, capsys, "health", "metrics", "--today", "2026-03-01")
    assert metrics["health_events_total"] == 1
    # Bare health still prints the system health report; the flu
    # programme above is overdue by the real current date, so the
    # health_records check warns instead of passing silently.
    report = run(db, capsys, "health")
    checks = {check["name"]: check for check in report["checks"]}  # type: ignore[union-attr]
    assert checks["health_records"]["status"] == "warn"
    assert "overdue" in checks["health_records"]["detail"]
    assert main(["--db", db, "health", "metrics", "--today", "2026-03-01"]) == 0
    assert "health_events_total: 1" in capsys.readouterr().out
