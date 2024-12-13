"""Yard CLI end to end: box, paddock, turnout, reports, errors."""

import json
from pathlib import Path

import pytest

from conftest import seed_db_refs
from hoofline.cli import main


def _run(db: str, capsys: pytest.CaptureFixture[str], command: str) -> dict[str, object]:
    """Run one --json command given as a space-separated string."""
    assert main(["--db", db, "--json", *command.split()]) == 0
    payload: dict[str, object] = json.loads(capsys.readouterr().out)
    return payload


def _code(db: str, command: str) -> int:
    return main(["--db", db, "--json", *command.split()])


PADDOCK = "paddock add --actor sam --name Top --area-m2 8000 --capacity-horses 4 --surface grass"


def test_box_cli_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    _run(db, capsys, "init --actor sam")
    seed_db_refs(db, horses=(7,))
    box = _run(
        db, capsys, "box add --actor sam --barn North --name B1 --size-m2-x10 144 --kind standard"
    )
    assert str(box["ref"]).startswith("BOX-")
    assignment = _run(
        db,
        capsys,
        f"box assign --actor sam --box-id {box['id']}"
        " --horse-id 7 --from-date 2027-01-01 --to-date 2027-02-01",
    )
    assert assignment["status"] == "active"
    listing = _run(db, capsys, "box list --on-date 2027-01-15")
    items = listing["items"]
    assert isinstance(items, list) and items[0]["occupied_horse_id"] == 7
    ended = _run(
        db,
        capsys,
        f"box unassign --actor jo --assignment-id {assignment['id']} --to-date 2027-01-20",
    )
    assert ended["status"] == "ended"
    occupancy = _run(db, capsys, "yard occupancy --on-date 2027-01-15")
    assert occupancy["boxes_occupied"] == 1 and occupancy["occupancy_bp"] == 10000


def test_turnout_cli_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    _run(db, capsys, "init --actor sam")
    seed_db_refs(db, horses=(7,))
    paddock = _run(db, capsys, PADDOCK)
    group = _run(
        db, capsys, f"turnout group create --actor sam --name Morning --paddock-id {paddock['id']}"
    )
    group = _run(
        db, capsys, f"turnout group add-horse --actor sam --group-id {group['id']} --horse-id 7"
    )
    assert group["horse_ids"] == [7]
    session = _run(
        db,
        capsys,
        f"turnout out --actor sam --group-id {group['id']}"
        " --date 2027-01-05 --out-at 2027-01-05T08:00:00Z",
    )
    assert session["status"] == "out"
    closed = _run(
        db,
        capsys,
        f"turnout in --actor sam --session-id {session['id']} --in-at 2027-01-05T12:00:00Z",
    )
    assert closed["status"] == "in"
    assert _run(db, capsys, "turnout list --date 2027-01-05")["total"] == 1
    counters = _run(db, capsys, "yard metrics")["counters"]
    assert isinstance(counters, dict) and counters["yard_paddocks_total"] == 1


def test_yard_cli_text_and_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    _run(db, capsys, "init --actor sam")
    assert main(["--db", db, *PADDOCK.split()]) == 0
    text = capsys.readouterr().out
    assert "name: Top" in text and "status: open" in text
    assert main(["--db", db, "paddock", "list"]) == 0
    assert "total=1" in capsys.readouterr().out
    # Blank actor is a validation error (exit 2), duplicate a conflict (4).
    blank = [
        "--db",
        db,
        "--json",
        "paddock",
        "add",
        "--actor",
        " ",
        "--name",
        "River",
        "--area-m2",
        "8000",
        "--capacity-horses",
        "4",
        "--surface",
        "grass",
    ]
    assert main(blank) == 2
    assert "validation_error" in capsys.readouterr().err
    assert _code(db, PADDOCK) == 4
    assert "conflict" in capsys.readouterr().err
    assert _code(db, "box show --id 999") == 3
    assert "not_found" in capsys.readouterr().err
