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
