"""Instructor/lesson CLI end to end: JSON mirrors text, exit codes."""

import json
from pathlib import Path

import pytest

from hoofline.cli import main


def run(capsys: pytest.CaptureFixture[str], db: str, *argv: str) -> dict:
    assert main(["--db", db, "--json", *argv]) == 0
    return json.loads(capsys.readouterr().out)


def seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    db = str(tmp_path / "yard.db")
    run(capsys, db, "init", "--actor", "jo")
    owner = run(
        capsys, db, "owner", "add", "--actor", "jo", "--kind", "person",
        "--display-name", "Sam Reed", "--status", "active",
    )
    horse = run(
        capsys, db, "horse", "add", "--actor", "jo", "--name", "Amber",
        "--breed", "Arabian", "--sex", "mare", "--birth-date", "2020-05-01",
        "--colour", "bay", "--height-cm", "152", "--status", "resident",
    )
    instructor = run(
        capsys, db, "instructor", "add", "--actor", "jo", "--name", "Pat Lane",
        "--qualifications", "BHS Stage 3", "--hourly-cents", "4500",
    )
    run(
        capsys, db, "lesson", "type", "set", "--actor", "jo", "--code", "PRIVATE",
        "--name", "Private lesson", "--duration-min", "60", "--price-cents", "6000",
        "--max-riders", "2", "--tax-bp", "1000",
    )
    refs = {"owner": owner["ref"], "horse": horse["ref"], "instructor": instructor["ref"]}
    return db, refs


def test_cli_book_complete_pay_flow(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, refs = seeded(capsys, tmp_path)
    booked = run(
        capsys, db, "lesson", "book", "--actor", "jo", "--type", "PRIVATE",
        "--instructor", refs["instructor"], "--starts-at", "2027-01-10T10:00:00Z",
        "--rider", f"{refs['owner']}:Sam Reed:{refs['horse']}",
    )
    assert booked["status"] == "booked"
    assert booked["total_cents"] == 6600
    completed = run(capsys, db, "lesson", "complete", booked["ref"], "--actor", "jo")
    assert completed["status"] == "completed"
    pay = run(
        capsys, db, "instructor", "pay", refs["instructor"],
        "--from", "2027-01-01", "--to", "2027-01-31",
    )
    assert pay["pay_cents"] == 4500
    listing = run(capsys, db, "lesson", "list", "--status", "completed")
    assert listing["total"] == 1
