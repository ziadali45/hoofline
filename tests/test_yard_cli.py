"""Yard CLI end to end: box, paddock, turnout, reports, errors."""

import json
from pathlib import Path

import pytest

from hoofline.cli import main


def _run(db: str, capsys: pytest.CaptureFixture[str], *argv: str) -> dict[str, object]:
    assert main(["--db", db, "--json", *argv]) == 0
    payload: dict[str, object] = json.loads(capsys.readouterr().out)
    return payload


def test_box_cli_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    _run(db, capsys, "init", "--actor", "sam")
    box = _run(db, capsys, "box", "add", "--actor", "sam", "--barn", "North",
               "--name", "B1", "--size-m2-x10", "144", "--kind", "standard")
    assert str(box["ref"]).startswith("BOX-")
    assignment = _run(db, capsys, "box", "assign", "--actor", "sam",
                      "--box-id", str(box["id"]), "--horse-id", "7",
                      "--from-date", "2027-01-01", "--to-date", "2027-02-01")
    assert assignment["status"] == "active"
    listing = _run(db, capsys, "box", "list", "--on-date", "2027-01-15")
    items = listing["items"]
    assert isinstance(items, list) and items[0]["occupied_horse_id"] == 7
    ended = _run(db, capsys, "box", "unassign", "--actor", "jo",
                 "--assignment-id", str(assignment["id"]), "--to-date", "2027-01-20")
    assert ended["status"] == "ended"
    occupancy = _run(db, capsys, "yard", "occupancy", "--on-date", "2027-01-15")
    assert occupancy["boxes_occupied"] == 1 and occupancy["occupancy_bp"] == 10000


def test_turnout_cli_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    _run(db, capsys, "init", "--actor", "sam")
    paddock = _run(db, capsys, "paddock", "add", "--actor", "sam", "--name", "Top",
                   "--area-m2", "8000", "--capacity-horses", "4",
                   "--surface", "grass")
    group = _run(db, capsys, "turnout", "group", "create", "--actor", "sam",
                 "--name", "Morning", "--paddock-id", str(paddock["id"]))
    group = _run(db, capsys, "turnout", "group", "add-horse", "--actor", "sam",
                 "--group-id", str(group["id"]), "--horse-id", "7")
    assert group["horse_ids"] == [7]
    session = _run(db, capsys, "turnout", "out", "--actor", "sam",
                   "--group-id", str(group["id"]), "--date", "2027-01-05",
                   "--out-at", "2027-01-05T08:00:00Z")
    assert session["status"] == "out"
    closed = _run(db, capsys, "turnout", "in", "--actor", "sam",
                  "--session-id", str(session["id"]),
                  "--in-at", "2027-01-05T12:00:00Z")
    assert closed["status"] == "in"
    listing = _run(db, capsys, "turnout", "list", "--date", "2027-01-05")
    assert listing["total"] == 1
    metrics = _run(db, capsys, "yard", "metrics")
    counters = metrics["counters"]
    assert isinstance(counters, dict) and counters["yard_paddocks_total"] == 1


def test_yard_cli_text_and_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "yard.db")
    _run(db, capsys, "init", "--actor", "sam")
    assert main(["--db", db, "paddock", "add", "--actor", "sam", "--name", "Top",
                 "--area-m2", "8000", "--capacity-horses", "4",
                 "--surface", "grass"]) == 0
    text = capsys.readouterr().out
    assert "name: Top" in text and "status: open" in text
    assert main(["--db", db, "paddock", "list"]) == 0
    assert "total=1" in capsys.readouterr().out
    # Blank actor is a validation error (exit 2), duplicate a conflict (4).
    assert main(["--db", db, "--json", "paddock", "add", "--actor", " ",
                 "--name", "River", "--area-m2", "8000",
                 "--capacity-horses", "4", "--surface", "grass"]) == 2
    assert "validation_error" in capsys.readouterr().err
    assert main(["--db", db, "--json", "paddock", "add", "--actor", "sam",
                 "--name", "Top", "--area-m2", "8000",
                 "--capacity-horses", "4", "--surface", "grass"]) == 4
    assert "conflict" in capsys.readouterr().err
    assert main(["--db", db, "--json", "box", "show", "--id", "999"]) == 3
    assert "not_found" in capsys.readouterr().err
