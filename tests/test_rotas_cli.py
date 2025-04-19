"""Rota CLI: staff/shift/rota/leave end to end in JSON and text."""

from __future__ import annotations

import json

import pytest
from conftest import run_cli

from hoofline.cli import main


def _seed(capsys: pytest.CaptureFixture[str], db: str) -> str:
    staff = run_cli(
        capsys, db, "staff", "add", "--actor", "mgr", "--name", "Jo Hart",
        "--role", "groom", "--hourly-cents", "1800", "--max-hours-week-x100", "3750",
    )
    run_cli(
        capsys, db, "shift", "define", "--actor", "mgr", "--code", "EARLY",
        "--name", "Early yard", "--starts-time", "06:00", "--ends-time", "14:00",
        "--break-min", "30",
    )
    return str(staff["ref"])


def test_cli_assign_clock_approve_pay(
    capsys: pytest.CaptureFixture[str], tmp_path: object
) -> None:
    db = str(tmp_path / "yard.db")  # type: ignore[operator]
    ref = _seed(capsys, db)
    item = run_cli(
        capsys, db, "rota", "assign", "--actor", "mgr", "--staff", ref,
        "--shift", "EARLY", "--date", "2026-01-05",
    )
    assert item["minutes"] == 450
    rota_ref = str(item["ref"])
    run_cli(capsys, db, "rota", "clock-in", rota_ref, "--actor", "jo",
            "--at", "2026-01-05T06:00:00Z")
    run_cli(capsys, db, "rota", "clock-out", rota_ref, "--actor", "jo",
            "--at", "2026-01-05T14:00:00Z")
    approved = run_cli(capsys, db, "rota", "approve", rota_ref, "--actor", "ana")
    assert approved["pay_cents"] == 13500
    pay = run_cli(capsys, db, "staff", "pay", ref,
                  "--from", "2026-01-05", "--to", "2026-01-11")
    assert pay["pay_cents"] == 13500
    week = run_cli(capsys, db, "rota", "week", "--staff", ref, "--date", "2026-01-08")
    assert week["assigned_minutes"] == 450
    metrics = run_cli(capsys, db, "rota", "metrics")
    assert metrics["staff_active"] == 1
