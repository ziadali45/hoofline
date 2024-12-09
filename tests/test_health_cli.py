"""Health CLI: pro/visit/vacc/worm/health records, JSON mirroring."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hoofline.cli import main


def run(db: str, capsys: pytest.CaptureFixture[str], *argv: str) -> dict[str, object]:
    assert main(["--db", db, "--json", *argv]) == 0
    payload: dict[str, object] = json.loads(capsys.readouterr().out)
    return payload


@pytest.fixture()
def db(tmp_path: Path) -> str:
    return str(tmp_path / "yard.db")


def add_pro(db: str, capsys: pytest.CaptureFixture[str]) -> str:
    pro = run(
        db, capsys, "pro", "add", "--actor", "jo", "--kind", "farrier",
        "--name", "Pat", "--email", "pat@example.com",
    )
    return str(pro["ref"])


def test_pro_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    ref = add_pro(db, capsys)
    shown = run(db, capsys, "pro", "show", ref)
    assert shown["name"] == "Pat" and shown["status"] == "active"
    listing = run(db, capsys, "pro", "list", "--kind", "farrier")
    assert listing["total"] == 1
    updated = run(db, capsys, "pro", "update", ref, "--actor", "jo",
                  "--phone", "+441234567890")
    assert updated["phone"] == "+441234567890"
    archived = run(db, capsys, "pro", "archive", ref, "--actor", "jo")
    assert archived["status"] == "archived"


def test_visit_cli_lifecycle_and_billing(
    db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    pro = add_pro(db, capsys)
    visit = run(
        db, capsys, "visit", "schedule", "--actor", "jo", "--horse-id", "7",
        "--professional", pro, "--scheduled-at", "2026-03-01T09:00:00Z",
        "--duration-min", "60", "--kind", "routine",
    )
    ref = str(visit["ref"])
    assert run(db, capsys, "visit", "confirm", ref, "--actor", "jo")["status"] == (
        "confirmed"
    )
    done = run(
        db, capsys, "visit", "complete", ref, "--actor", "jo",
        "--findings", "shod", "--cost-cents", "9000",
        "--completed-at", "2026-03-01T10:00:00Z", "--interval-days", "42",
        "--bill", "--bill-owner-id", "3",
    )
    assert done["billing_status"] == "pending_invoice"
    assert done["billed_cents"] == 9000 and done["next_due_on"] == "2026-04-12"
    listing = run(db, capsys, "visit", "list", "--horse-id", "7")
    assert listing["total"] == 1
    # Completing again is a conflict with exit code 4.
    assert main(["--db", db, "--json", "visit", "complete", ref, "--actor", "jo",
                 "--findings", "again", "--cost-cents", "1"]) == 4
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "conflict"


def test_vacc_and_worm_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    programme = run(
        db, capsys, "vacc", "programme", "set", "--actor", "jo",
        "--horse-id", "7", "--vaccine", "flu", "--interval-days", "365",
        "--last-on", "2025-03-01",
    )
    assert programme["next_due_on"] == "2026-03-01"
    recorded = run(
        db, capsys, "vacc", "record", "--actor", "jo", "--horse-id", "7",
        "--vaccine", "flu", "--given-on", "2026-03-01", "--batch", "B-1",
        "--given-by", "Dr Vera",
    )
    assert recorded["programme"]["next_due_on"] == "2027-03-01"  # type: ignore[index]
    run(
        db, capsys, "worm", "programme", "set", "--actor", "jo",
        "--horse-id", "7", "--product", "ivermectin",
        "--interval-days", "84", "--last-on", "2026-01-01",
    )
    wormed = run(
        db, capsys, "worm", "record", "--actor", "jo", "--horse-id", "7",
        "--product", "ivermectin", "--given-on", "2026-03-26",
        "--dose-mg", "6000", "--weight-kg-x10", "5000",
    )
    assert wormed["record"]["dose_mg_per_kg_x100"] == 1200  # type: ignore[index]
    due = run(db, capsys, "worm", "due", "--today", "2026-06-10",
              "--window-days", "14")
    assert due["total"] == 1 and due["today"] == "2026-06-10"
    records = run(db, capsys, "vacc", "records", "--horse-id", "7")
    assert records["total"] == 1
    listing = run(db, capsys, "worm", "programme", "list")
    assert listing["total"] == 1
    archived = run(
        db, capsys, "worm", "programme", "archive", "--actor", "jo",
        "--horse-id", "7", "--product", "ivermectin",
    )
    assert archived["status"] == "archived"


def test_health_records_cli_and_bare_health(
    db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    event = run(
        db, capsys, "health", "event", "add", "--actor", "jo",
        "--horse-id", "7", "--kind", "injury", "--detail", "cut",
        "--severity", "3", "--at", "2026-03-01T08:00:00Z",
    )
    assert event["severity"] == 3
    listing = run(db, capsys, "health", "event", "list", "--horse-id", "7")
    assert listing["total"] == 1
    run(
        db, capsys, "vacc", "programme", "set", "--actor", "jo",
        "--horse-id", "7", "--vaccine", "flu", "--interval-days", "365",
        "--last-on", "2025-03-05",
    )
    due = run(db, capsys, "health", "due", "--today", "2026-03-01",
              "--window-days", "14")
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
    # Text output mirrors JSON fields.
    assert main(["--db", db, "health", "metrics", "--today", "2026-03-01"]) == 0
    text = capsys.readouterr().out
    assert "health_events_total: 1" in text
