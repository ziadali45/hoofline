"""Arena CLI: add, rate, book, confirm, timetable, metrics."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import run_cli
from hoofline.cli import main


def seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    owner = run_cli(
        capsys,
        db,
        "owner",
        "add",
        "--actor",
        "jo",
        "--kind",
        "person",
        "--display-name",
        "Sam Reed",
        "--status",
        "active",
    )
    yard_arena = run_cli(
        capsys,
        db,
        "arena",
        "add",
        "--actor",
        "jo",
        "--name",
        "Indoor School",
        "--surface",
        "sand",
        "--indoor",
        "--capacity-horses",
        "4",
    )
    run_cli(
        capsys,
        db,
        "arena",
        "rate",
        "set",
        "--actor",
        "jo",
        "--arena",
        yard_arena["ref"],
        "--purpose",
        "schooling",
        "--hourly-cents",
        "2000",
        "--tax-bp",
        "1000",
    )
    return db, {"owner": owner["ref"], "arena": yard_arena["ref"]}


def test_arena_cli_booking_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = seeded(capsys, tmp_path)
    booking = run_cli(
        capsys,
        db,
        "arena",
        "book",
        "--actor",
        "jo",
        "--arena",
        refs["arena"],
        "--owner",
        refs["owner"],
        "--starts-at",
        "2027-01-10T10:00:00Z",
        "--ends-at",
        "2027-01-10T11:00:00Z",
        "--purpose",
        "schooling",
        "--riders",
        "2",
        "--at",
        "2027-01-01T08:00:00Z",
    )
    assert booking["status"] == "held"
    assert booking["fee_cents"] == 2000
    confirmed = run_cli(
        capsys,
        db,
        "arena",
        "confirm",
        booking["ref"],
        "--actor",
        "jo",
        "--at",
        "2027-01-01T09:00:00Z",
    )
    assert confirmed["status"] == "confirmed"
    listing = run_cli(capsys, db, "arena", "bookings", "--status", "confirmed")
    assert listing["total"] == 1
    shown = run_cli(capsys, db, "arena", "booking", booking["ref"])
    assert shown["ref"] == booking["ref"]


def test_arena_cli_block_series_timetable_metrics(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, refs = seeded(capsys, tmp_path)
    block = run_cli(
        capsys,
        db,
        "arena",
        "block",
        "add",
        "--actor",
        "jo",
        "--arena",
        refs["arena"],
        "--starts-at",
        "2027-01-11T09:00:00Z",
        "--ends-at",
        "2027-01-11T12:00:00Z",
        "--kind",
        "maintenance",
        "--reason",
        "levelling",
    )
    assert block["kind"] == "maintenance"
    series = run_cli(
        capsys,
        db,
        "arena",
        "series",
        "create",
        "--actor",
        "jo",
        "--arena",
        refs["arena"],
        "--owner",
        refs["owner"],
        "--purpose",
        "schooling",
        "--weekday",
        "0",
        "--start-time",
        "10:00",
        "--duration-min",
        "60",
        "--from",
        "2027-01-04",
        "--to",
        "2027-01-18",
        "--riders",
        "2",
        "--skip-conflicts",
    )
    assert len(series["created"]) == 2
    assert series["skipped"][0]["date"] == "2027-01-11"
    table = run_cli(
        capsys, db, "arena", "timetable", "--arena", refs["arena"], "--date", "2027-01-11"
    )
    assert table["items"][0]["kind"] == "block"
    metrics = run_cli(capsys, db, "arena", "metrics")
    assert metrics["bookings_total"] == 2
    assert metrics["blocks_active"] == 1
    cancelled = run_cli(
        capsys, db, "arena", "series", "cancel", series["ref"], "--actor", "jo", "--reason", "done"
    )
    assert cancelled["cancelled_bookings"] == 2


def test_arena_cli_text_health_and_errors(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, refs = seeded(capsys, tmp_path)
    assert main(["--db", db, "arena", "list"]) == 0
    text = capsys.readouterr().out
    assert "Indoor School" in text
    assert "capacity_horses: 4" in text
    health = run_cli(capsys, db, "health")
    checks = {check["name"]: check for check in health["checks"]}
    assert checks["arena"]["status"] == "ok"
    assert health["metrics"]["arena"]["arenas_total"] == 1
    assert main(["--db", db, "metrics"]) == 0
    assert "hoofline_arena_arenas_total 1" in capsys.readouterr().out
    code = main(
        [
            "--db",
            db,
            "--json",
            "arena",
            "book",
            "--actor",
            "jo",
            "--arena",
            refs["arena"],
            "--owner",
            refs["owner"],
            "--starts-at",
            "2027-01-10T11:00:00Z",
            "--ends-at",
            "2027-01-10T10:00:00Z",
            "--purpose",
            "schooling",
            "--riders",
            "2",
        ]
    )
    assert code == 2
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "validation_error"
