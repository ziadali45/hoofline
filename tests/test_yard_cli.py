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
