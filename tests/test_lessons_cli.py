"""Instructor/lesson CLI end to end: JSON mirrors text, exit codes."""

import json
from pathlib import Path

import pytest

from conftest import lesson_cli_seeded, run_cli
from hoofline.cli import main


def test_cli_book_complete_pay_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = lesson_cli_seeded(capsys, tmp_path)
    booked = run_cli(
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
    completed = run_cli(capsys, db, "lesson", "complete", booked["ref"], "--actor", "jo")
    assert completed["status"] == "completed"
    pay = run_cli(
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
    listing = run_cli(capsys, db, "lesson", "list", "--status", "completed")
    assert listing["total"] == 1


def test_cli_package_credit_cancel_refund(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, refs = lesson_cli_seeded(capsys, tmp_path)
    package = run_cli(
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
    booked = run_cli(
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
    cancelled = run_cli(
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
    balance = run_cli(capsys, db, "lesson", "package", "balance", package["ref"])
    assert balance["credits_used"] == 0
    packages = run_cli(capsys, db, "lesson", "package", "list", "--owner", refs["owner"])
    assert packages["total"] == 1


def test_cli_text_mirrors_json_and_errors(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, refs = lesson_cli_seeded(capsys, tmp_path)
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
    db, refs = lesson_cli_seeded(capsys, tmp_path)
    assert run_cli(capsys, db, "instructor", "list")["total"] == 1
    assert run_cli(capsys, db, "lesson", "type", "list")["total"] == 1
    assert run_cli(capsys, db, "lesson", "type", "show", "PRIVATE")["duration_min"] == 60
    booked = run_cli(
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
    owner2 = run_cli(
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
    updated = run_cli(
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
    noted = run_cli(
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
    shown = run_cli(capsys, db, "lesson", "show", booked["ref"])
    assert shown["rider_count"] == 2
    no_show = run_cli(capsys, db, "lesson", "no-show", booked["ref"], "--actor", "jo")
    assert no_show["status"] == "no_show"
    inactive = run_cli(capsys, db, "instructor", "deactivate", refs["instructor"], "--actor", "jo")
    assert inactive["status"] == "inactive"
    active = run_cli(capsys, db, "instructor", "activate", refs["instructor"], "--actor", "jo")
    assert active["status"] == "active"
    metrics = run_cli(capsys, db, "lesson", "metrics")
    assert metrics["lessons_total"] == 1
    assert metrics["lessons_by_status"] == {"no_show": 1}
    health = run_cli(capsys, db, "health")
    names = [entry["name"] for entry in health["checks"]]
    assert "lessons" in names
