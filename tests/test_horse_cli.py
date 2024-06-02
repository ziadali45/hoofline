"""Horse CLI end to end through ``hoofline.cli.main`` with --json."""

import json
from pathlib import Path

import pytest

from hoofline.cli import main


def run(db: Path, capsys: pytest.CaptureFixture[str], *argv: str) -> dict:
    code = main(["--db", str(db), "--json", *argv])
    out, _err = capsys.readouterr()
    assert code == 0, out
    return json.loads(out)  # type: ignore[no-any-return]


def add_amber(db: Path, capsys: pytest.CaptureFixture[str]) -> str:
    horse = run(db, capsys, "horse", "add", "--actor", "mgr", "--name", "Amber",
                "--breed", "Arabian", "--sex", "mare", "--birth-date",
                "2020-05-01", "--colour", "bay", "--height-cm", "152",
                "--status", "resident")
    return str(horse["ref"])


def test_cli_add_show_list_owner_passport(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "yard.db"
    ref = add_amber(db, capsys)
    owners = run(db, capsys, "horse", "owner", "set-shares", ref, "--actor",
                 "mgr", "--share", "11:6000:primary", "--share", "12:4000")
    assert owners["owners"][0]["share_bp"] == 6000
    passport = run(db, capsys, "horse", "passport", "set", ref, "--actor",
                   "mgr", "--number", "GB-1", "--issuer", "Weatherbys",
                   "--issued-on", "2021-01-10", "--expires-on", "2031-01-09",
                   "--microchip", "981020031234567")
    assert passport["microchip"] == "981020031234567"
    shown = run(db, capsys, "horse", "show", ref)
    assert shown["name"] == "Amber"
    assert shown["passport_warning"] is None
    listing = run(db, capsys, "horse", "list", "--status", "resident")
    assert listing["total"] == 1
    assert listing["items"][0]["ref"] == ref
    stats = run(db, capsys, "horse", "stats")
    assert stats["total"] == 1
    assert stats["passport_missing"] == 0
