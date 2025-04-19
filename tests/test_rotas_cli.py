"""Rota CLI: staff/shift/rota/leave end to end in JSON and text."""

from __future__ import annotations

import json

import pytest

from conftest import run_cli
from hoofline.cli import main


def _seed(capsys: pytest.CaptureFixture[str], db: str) -> str:
    staff = run_cli(
        capsys,
        db,
        "staff",
        "add",
        "--actor",
        "mgr",
        "--name",
        "Jo Hart",
        "--role",
        "groom",
        "--hourly-cents",
        "1800",
        "--max-hours-week-x100",
        "3750",
    )
    run_cli(
        capsys,
        db,
        "shift",
        "define",
        "--actor",
        "mgr",
        "--code",
        "EARLY",
        "--name",
        "Early yard",
        "--starts-time",
        "06:00",
        "--ends-time",
        "14:00",
        "--break-min",
        "30",
    )
    return str(staff["ref"])


def test_cli_assign_clock_approve_pay(capsys: pytest.CaptureFixture[str], tmp_path: object) -> None:
    db = str(tmp_path / "yard.db")  # type: ignore[operator]
    ref = _seed(capsys, db)
    item = run_cli(
        capsys,
        db,
        "rota",
        "assign",
        "--actor",
        "mgr",
        "--staff",
        ref,
        "--shift",
        "EARLY",
        "--date",
        "2026-01-05",
    )
    assert item["minutes"] == 450
    rota_ref = str(item["ref"])
    run_cli(
        capsys, db, "rota", "clock-in", rota_ref, "--actor", "jo", "--at", "2026-01-05T06:00:00Z"
    )
    run_cli(
        capsys, db, "rota", "clock-out", rota_ref, "--actor", "jo", "--at", "2026-01-05T14:00:00Z"
    )
    approved = run_cli(capsys, db, "rota", "approve", rota_ref, "--actor", "ana")
    assert approved["pay_cents"] == 13500
    pay = run_cli(capsys, db, "staff", "pay", ref, "--from", "2026-01-05", "--to", "2026-01-11")
    assert pay["pay_cents"] == 13500
    week = run_cli(capsys, db, "rota", "week", "--staff", ref, "--date", "2026-01-08")
    assert week["assigned_minutes"] == 450
    metrics = run_cli(capsys, db, "rota", "metrics")
    assert metrics["staff_active"] == 1


def test_cli_leave_and_swap(capsys: pytest.CaptureFixture[str], tmp_path: object) -> None:
    db = str(tmp_path / "yard.db")  # type: ignore[operator]
    ref = _seed(capsys, db)
    ana = run_cli(
        capsys,
        db,
        "staff",
        "add",
        "--actor",
        "mgr",
        "--name",
        "Ana Ruiz",
        "--role",
        "manager",
        "--hourly-cents",
        "3000",
        "--max-hours-week-x100",
        "4000",
    )
    item = run_cli(
        capsys,
        db,
        "rota",
        "assign",
        "--actor",
        "mgr",
        "--staff",
        ref,
        "--shift",
        "EARLY",
        "--date",
        "2026-01-05",
    )
    swapped = run_cli(
        capsys,
        db,
        "rota",
        "swap",
        str(item["ref"]),
        "--actor",
        "mgr",
        "--staff",
        str(ana["ref"]),
        "--reason",
        "Jo is ill",
    )
    assert swapped["staff_ref"] == ana["ref"]
    leave = run_cli(
        capsys,
        db,
        "leave",
        "request",
        "--actor",
        "mgr",
        "--staff",
        ref,
        "--from",
        "2026-02-02",
        "--to",
        "2026-02-06",
        "--kind",
        "annual",
    )
    approved = run_cli(capsys, db, "leave", "approve", str(leave["ref"]), "--actor", "ana")
    assert approved["status"] == "approved"
    listing = run_cli(capsys, db, "leave", "list", "--staff", ref, "--status", "approved")
    assert listing["total"] == 1
    absent = run_cli(
        capsys, db, "rota", "absent", str(swapped["ref"]), "--actor", "mgr", "--reason", "sick"
    )
    assert absent["status"] == "absent"


def test_cli_text_mirror_and_exit_codes(
    capsys: pytest.CaptureFixture[str], tmp_path: object
) -> None:
    db = str(tmp_path / "yard.db")  # type: ignore[operator]
    ref = _seed(capsys, db)
    assert main(["--db", db, "staff", "show", ref]) == 0
    text = capsys.readouterr().out
    assert f"ref: {ref}" in text
    assert "hourly_cents: 1800" in text
    # Unknown staff is a typed not-found (exit 3), bad sort validation (2).
    assert main(["--db", db, "--json", "staff", "show", "STF-XXXXXX"]) == 3
    err = json.loads(capsys.readouterr().err)
    assert err["error"] == "not_found"
    assert main(["--db", db, "staff", "list", "--sort", "salary"]) == 2
    capsys.readouterr()
