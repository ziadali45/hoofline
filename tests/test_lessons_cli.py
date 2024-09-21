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
    horse = run(
        capsys,
        db,
        "horse",
        "add",
        "--actor",
        "jo",
        "--name",
        "Amber",
        "--breed",
        "Arabian",
        "--sex",
        "mare",
        "--birth-date",
        "2020-05-01",
        "--colour",
        "bay",
        "--height-cm",
        "152",
        "--status",
        "resident",
    )
    instructor = run(
        capsys,
        db,
        "instructor",
        "add",
        "--actor",
        "jo",
        "--name",
        "Pat Lane",
        "--qualifications",
        "BHS Stage 3",
        "--hourly-cents",
        "4500",
    )
    run(
        capsys,
        db,
        "lesson",
        "type",
        "set",
        "--actor",
        "jo",
        "--code",
        "PRIVATE",
        "--name",
        "Private lesson",
        "--duration-min",
        "60",
        "--price-cents",
        "6000",
        "--max-riders",
        "2",
        "--tax-bp",
        "1000",
    )
    refs = {"owner": owner["ref"], "horse": horse["ref"], "instructor": instructor["ref"]}
    return db, refs


def test_cli_book_complete_pay_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = seeded(capsys, tmp_path)
    booked = run(
        capsys,
        db,
        "lesson",
        "book",
        "--actor",
        "jo",
        "--type",
        "PRIVATE",
        "--instructor",
        refs["instructor"],
        "--starts-at",
        "2027-01-10T10:00:00Z",
        "--rider",
        f"{refs['owner']}:Sam Reed:{refs['horse']}",
    )
    assert booked["status"] == "booked"
    assert booked["total_cents"] == 6600
    completed = run(capsys, db, "lesson", "complete", booked["ref"], "--actor", "jo")
    assert completed["status"] == "completed"
    pay = run(
        capsys,
        db,
        "instructor",
        "pay",
        refs["instructor"],
        "--from",
        "2027-01-01",
        "--to",
        "2027-01-31",
    )
    assert pay["pay_cents"] == 4500
    listing = run(capsys, db, "lesson", "list", "--status", "completed")
    assert listing["total"] == 1


def test_cli_package_credit_cancel_refund(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, refs = seeded(capsys, tmp_path)
    package = run(
        capsys,
        db,
        "lesson",
        "package",
        "sell",
        "--actor",
        "jo",
        "--owner",
        refs["owner"],
        "--type",
        "PRIVATE",
        "--credits",
        "4",
        "--expires-on",
        "2099-06-30",
        "--price-cents",
        "20000",
    )
    assert package["credits_remaining"] == 4
    booked = run(
        capsys,
        db,
        "lesson",
        "book",
        "--actor",
        "jo",
        "--type",
        "PRIVATE",
        "--instructor",
        refs["instructor"],
        "--starts-at",
        "2099-01-10T10:00:00Z",
        "--rider",
        f"{refs['owner']}:Sam Reed",
        "--package",
        package["ref"],
    )
    assert booked["credit_state"] == "reserved"
    cancelled = run(
        capsys,
        db,
        "lesson",
        "cancel",
        booked["ref"],
        "--actor",
        "jo",
        "--at",
        "2099-01-08T10:00:00Z",
        "--reason",
        "plans changed",
    )
    assert cancelled["credit_state"] == "refunded"
    balance = run(capsys, db, "lesson", "package", "balance", package["ref"])
    assert balance["credits_used"] == 0
    packages = run(capsys, db, "lesson", "package", "list", "--owner", refs["owner"])
    assert packages["total"] == 1


def test_cli_text_mirrors_json_and_errors(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, refs = seeded(capsys, tmp_path)
    assert main(["--db", db, "instructor", "show", refs["instructor"]]) == 0
    text = capsys.readouterr().out
    assert f"ref: {refs['instructor']}" in text
    assert "hourly_cents: 4500" in text
    assert "status: active" in text
    # Unknown lesson: not-found exit code 3, error JSON on stderr.
    assert main(["--db", db, "--json", "lesson", "show", "LES-XXXXXX"]) == 3
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "not_found"
    # Blank actor is a validation error, exit 2.
    code = main(
        [
            "--db",
            db,
            "--json",
            "instructor",
            "add",
            "--actor",
            " ",
            "--name",
            "No One",
            "--hourly-cents",
            "100",
        ]
    )
    assert code == 2
    capsys.readouterr()
    # Malformed rider spec is a validation error, exit 2.
    code = main(
        [
            "--db",
            db,
            "--json",
            "lesson",
            "book",
            "--actor",
            "jo",
            "--type",
            "PRIVATE",
            "--instructor",
            refs["instructor"],
            "--starts-at",
            "2027-01-10T10:00:00Z",
            "--rider",
            "nonsense",
        ]
    )
    assert code == 2


def test_cli_remaining_commands(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = seeded(capsys, tmp_path)
    assert run(capsys, db, "instructor", "list")["total"] == 1
    assert run(capsys, db, "lesson", "type", "list")["total"] == 1
    assert run(capsys, db, "lesson", "type", "show", "PRIVATE")["duration_min"] == 60
    booked = run(
        capsys,
        db,
        "lesson",
        "book",
        "--actor",
        "jo",
        "--type",
        "PRIVATE",
        "--instructor",
        refs["instructor"],
        "--starts-at",
        "2027-01-10T10:00:00Z",
        "--rider",
        f"{refs['owner']}:Sam Reed",
    )
    owner2 = run(
        capsys,
        db,
        "owner",
        "add",
        "--actor",
        "jo",
        "--kind",
        "person",
        "--display-name",
        "Alex Kim",
        "--status",
        "active",
    )
    updated = run(
        capsys,
        db,
        "lesson",
        "add-rider",
        booked["ref"],
        "--actor",
        "jo",
        "--owner",
        owner2["ref"],
        "--rider-name",
        "Alex Kim",
    )
    assert updated["rider_count"] == 2
    noted = run(
        capsys,
        db,
        "lesson",
        "note",
        booked["ref"],
        "--actor",
        "jo",
        "--notes",
        "Bring cones.",
    )
    assert noted["notes"] == "Bring cones."
    shown = run(capsys, db, "lesson", "show", booked["ref"])
    assert shown["rider_count"] == 2
    no_show = run(capsys, db, "lesson", "no-show", booked["ref"], "--actor", "jo")
    assert no_show["status"] == "no_show"
    inactive = run(capsys, db, "instructor", "deactivate", refs["instructor"], "--actor", "jo")
    assert inactive["status"] == "inactive"
    active = run(capsys, db, "instructor", "activate", refs["instructor"], "--actor", "jo")
    assert active["status"] == "active"
    metrics = run(capsys, db, "lesson", "metrics")
    assert metrics["lessons_total"] == 1
    assert metrics["lessons_by_status"] == {"no_show": 1}
    health = run(capsys, db, "health")
    names = [entry["name"] for entry in health["checks"]]
    assert "lessons" in names
