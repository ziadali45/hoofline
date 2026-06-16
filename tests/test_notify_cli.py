"""Notify/digest CLI: rule to sweep to send to digest, JSON mirror."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.conftest import run_cli

from hoofline.cli import main


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> str:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    run_cli(
        capsys,
        db,
        "notify",
        "rule",
        "set",
        "--actor",
        "jo",
        "--code",
        "INV-DUE",
        "--event",
        "invoice_due",
        "--channel",
        "log",
        "--lead-days",
        "3",
    )
    run_cli(
        capsys,
        db,
        "notify",
        "schedule",
        "set",
        "--actor",
        "jo",
        "--code",
        "DAILY",
        "--cron",
        "0 7 * * *",
    )
    return db


def test_cli_queue_sweep_send_digest(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    queued = run_cli(
        capsys,
        db,
        "notify",
        "queue",
        "--actor",
        "jo",
        "--rule",
        "INV-DUE",
        "--entity-type",
        "invoice",
        "--entity-id",
        "INV-1",
        "--recipient",
        "yard",
        "--subject",
        "Invoice due",
        "--body",
        "Balance 12000 USD cents.",
        "--due-at",
        "2027-01-08",
        "--at",
        "2027-01-05T09:00:00Z",
    )
    assert queued["status"] == "queued"
    swept = run_cli(
        capsys,
        db,
        "notify",
        "sweep",
        "--actor",
        "jo",
        "--today",
        "2027-01-05",
        "--schedule",
        "DAILY",
        "--at",
        "2027-01-05T07:00:00Z",
    )
    assert swept["created"] == 0  # no invoices seeded; manual queue only
    listing = run_cli(capsys, db, "notify", "list", "--status", "queued")
    assert listing["total"] == 1
    sent = run_cli(
        capsys, db, "notify", "send-pending", "--actor", "jo", "--at", "2027-01-05T10:00:00Z"
    )
    assert sent["sent"] == 1 and sent["refs"]["sent"] == [queued["ref"]]
    shown = run_cli(capsys, db, "notify", "show", queued["ref"])
    assert shown["status"] == "sent"
    deliveries = run_cli(capsys, db, "notify", "deliveries", "--ref", queued["ref"])
    assert deliveries["total"] == 1
    digest = run_cli(
        capsys,
        db,
        "digest",
        "generate",
        "--actor",
        "jo",
        "--period",
        "2027-01-05",
        "--at",
        "2027-01-05T23:00:00Z",
    )
    assert (digest["total_count"], digest["sent_count"]) == (1, 1)
    assert run_cli(capsys, db, "digest", "show", "2027-01-05")["period"] == "2027-01-05"
    metrics = run_cli(capsys, db, "notify", "metrics")
    assert metrics["notifications_total"] == 1 and metrics["rules_enabled"] == 1


def test_cli_rule_schedule_views_and_toggles(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = _seeded(capsys, tmp_path)
    assert run_cli(capsys, db, "notify", "rule", "show", "INV-DUE")["lead_days"] == 3
    assert run_cli(capsys, db, "notify", "rule", "list")["total"] == 1
    off = run_cli(capsys, db, "notify", "rule", "disable", "INV-DUE", "--actor", "jo")
    assert off["enabled"] is False
    assert run_cli(capsys, db, "notify", "schedule", "show", "DAILY")["cron_like"] == "0 7 * * *"
    assert run_cli(capsys, db, "notify", "schedule", "list", "--enabled")["total"] == 1
    assert run_cli(capsys, db, "digest", "list")["total"] == 0


def test_cli_text_mirror_and_exit_codes(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    assert main(["--db", db, "notify", "rule", "show", "INV-DUE"]) == 0
    text = capsys.readouterr().out
    assert "code: INV-DUE" in text and "lead_days: 3" in text
    assert main(["--db", db, "--json", "notify", "show", "NTF-NOPE01"]) == 3
    err = capsys.readouterr().err
    assert '"error": "not_found"' in err
    assert (
        main(
            [
                "--db",
                db,
                "notify",
                "rule",
                "set",
                "--actor",
                "jo",
                "--code",
                "X-1",
                "--event",
                "invoice_due",
                "--channel",
                "log",
                "--lead-days",
                "-1",
            ]
        )
        == 2
    )
    capsys.readouterr()
    assert main(["--db", db, "notify", "sweep", "--actor", "jo", "--schedule", "NOPE"]) == 3
    capsys.readouterr()


def test_cli_health_and_metrics_wiring(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    health = run_cli(capsys, db, "health")
    checks = {check["name"]: check for check in health["checks"]}
    assert checks["notifications"]["status"] == "ok"
    assert health["metrics"]["notifications"]["rules_enabled"] == 1
    assert main(["--db", db, "metrics"]) == 0
    out = capsys.readouterr().out
    assert "notifications_rules_enabled" in out
