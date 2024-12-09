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
        db,
        capsys,
        "pro",
        "add",
        "--actor",
        "jo",
        "--kind",
        "farrier",
        "--name",
        "Pat",
        "--email",
        "pat@example.com",
    )
    return str(pro["ref"])


def test_pro_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    ref = add_pro(db, capsys)
    shown = run(db, capsys, "pro", "show", ref)
    assert shown["name"] == "Pat" and shown["status"] == "active"
    listing = run(db, capsys, "pro", "list", "--kind", "farrier")
    assert listing["total"] == 1
    updated = run(db, capsys, "pro", "update", ref, "--actor", "jo", "--phone", "+441234567890")
    assert updated["phone"] == "+441234567890"
    archived = run(db, capsys, "pro", "archive", ref, "--actor", "jo")
    assert archived["status"] == "archived"


def test_visit_cli_lifecycle_and_billing(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    pro = add_pro(db, capsys)
    visit = run(
        db,
        capsys,
        "visit",
        "schedule",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--professional",
        pro,
        "--scheduled-at",
        "2026-03-01T09:00:00Z",
        "--duration-min",
        "60",
        "--kind",
        "routine",
    )
    ref = str(visit["ref"])
    assert run(db, capsys, "visit", "confirm", ref, "--actor", "jo")["status"] == ("confirmed")
    done = run(
        db,
        capsys,
        "visit",
        "complete",
        ref,
        "--actor",
        "jo",
        "--findings",
        "shod",
        "--cost-cents",
        "9000",
        "--completed-at",
        "2026-03-01T10:00:00Z",
        "--interval-days",
        "42",
        "--bill",
        "--bill-owner-id",
        "3",
    )
    assert done["billing_status"] == "pending_invoice"
    assert done["billed_cents"] == 9000 and done["next_due_on"] == "2026-04-12"
    listing = run(db, capsys, "visit", "list", "--horse-id", "7")
    assert listing["total"] == 1
    # Completing again is a conflict with exit code 4.
    assert (
        main(
            [
                "--db",
                db,
                "--json",
                "visit",
                "complete",
                ref,
                "--actor",
                "jo",
                "--findings",
                "again",
                "--cost-cents",
                "1",
            ]
        )
        == 4
    )
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "conflict"


def test_visit_cli_no_show_cancel_reschedule(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    pro = add_pro(db, capsys)
    visit = run(
        db,
        capsys,
        "visit",
        "schedule",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--professional",
        pro,
        "--scheduled-at",
        "2026-03-01T09:00:00Z",
        "--duration-min",
        "60",
        "--kind",
        "routine",
    )
    moved = run(
        db,
        capsys,
        "visit",
        "reschedule",
        str(visit["ref"]),
        "--actor",
        "jo",
        "--scheduled-at",
        "2026-03-02T09:00:00Z",
        "--duration-min",
        "30",
        "--reason",
        "rain",
    )
    assert moved["rescheduled_from_ref"] == visit["ref"]
    shown = run(db, capsys, "visit", "show", str(moved["ref"]))
    assert shown["duration_min"] == 30
    no_show = run(db, capsys, "visit", "no-show", str(moved["ref"]), "--actor", "jo")
    assert no_show["status"] == "no_show"
    second = run(
        db,
        capsys,
        "visit",
        "schedule",
        "--actor",
        "jo",
        "--horse-id",
        "7",
        "--professional",
        pro,
        "--scheduled-at",
        "2026-03-03T09:00:00Z",
        "--duration-min",
        "60",
        "--kind",
        "followup",
    )
    cancelled = run(
        db,
        capsys,
        "visit",
        "cancel",
        str(second["ref"]),
        "--actor",
        "jo",
        "--reason",
        "owner away",
    )
    assert cancelled["status"] == "cancelled"
