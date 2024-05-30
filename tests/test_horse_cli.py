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
    horse = run(
        db,
        capsys,
        "horse",
        "add",
        "--actor",
        "mgr",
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
    return str(horse["ref"])


def test_cli_add_show_list_owner_passport(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "yard.db"
    ref = add_amber(db, capsys)
    owners = run(
        db,
        capsys,
        "horse",
        "owner",
        "set-shares",
        ref,
        "--actor",
        "mgr",
        "--share",
        "11:6000:primary",
        "--share",
        "12:4000",
    )
    assert owners["owners"][0]["share_bp"] == 6000
    passport = run(
        db,
        capsys,
        "horse",
        "passport",
        "set",
        ref,
        "--actor",
        "mgr",
        "--number",
        "GB-1",
        "--issuer",
        "Weatherbys",
        "--issued-on",
        "2021-01-10",
        "--expires-on",
        "2031-01-09",
        "--microchip",
        "981020031234567",
    )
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


def test_cli_measure_flag_note_transitions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "yard.db"
    ref = add_amber(db, capsys)
    measured = run(
        db,
        capsys,
        "horse",
        "measure",
        "add",
        ref,
        "--actor",
        "groom",
        "--on",
        "2026-12-20",
        "--weight-kg-x10",
        "5125",
        "--condition-score",
        "6",
    )
    assert measured["weight_kg"] == "512.5"
    flag = run(
        db,
        capsys,
        "horse",
        "flag",
        "add",
        ref,
        "--actor",
        "vet",
        "--kind",
        "isolation",
        "--detail",
        "new arrival",
    )
    cleared = run(
        db, capsys, "horse", "flag", "clear", ref, "--actor", "vet", "--flag-id", str(flag["id"])
    )
    assert cleared["is_active"] == 0
    note = run(
        db,
        capsys,
        "horse",
        "note",
        "add",
        ref,
        "--actor",
        "mgr",
        "--body",
        "loads well",
        "--pinned",
    )
    assert note["pinned"] == 1
    away = run(db, capsys, "horse", "away", ref, "--actor", "mgr")
    assert away["status"] == "away"
    back = run(db, capsys, "horse", "return", ref, "--actor", "mgr")
    assert back["status"] == "resident"
    updated = run(db, capsys, "horse", "update", ref, "--actor", "mgr", "--colour", "chestnut")
    assert updated["colour"] == "chestnut"


def test_cli_errors_and_text_mode(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "yard.db"
    ref = add_amber(db, capsys)
    code = main(
        [
            "--db",
            str(db),
            "--json",
            "horse",
            "owner",
            "set-shares",
            ref,
            "--actor",
            "mgr",
            "--share",
            "11:9999:primary",
        ]
    )
    _out, err = capsys.readouterr()
    assert code == 2
    assert json.loads(err)["error"] == "validation_error"
    code = main(["--db", str(db), "--json", "horse", "show", "HRS-XXXXXX"])
    _out, err = capsys.readouterr()
    assert code == 3
    code = main(["--db", str(db), "horse", "list"])
    out, _err = capsys.readouterr()
    assert code == 0
    assert ref in out and "Amber" in out and "total 1" in out


def test_cli_lists_passport_show_retire_deceased(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "yard.db"
    ref = add_amber(db, capsys)
    run(
        db,
        capsys,
        "horse",
        "passport",
        "set",
        ref,
        "--actor",
        "mgr",
        "--number",
        "GB-9",
        "--issuer",
        "FEI",
        "--issued-on",
        "2021-01-10",
        "--expires-on",
        "2031-01-09",
        "--microchip",
        "981020031234599",
    )
    assert run(db, capsys, "horse", "passport", "show", ref)["number"] == "GB-9"
    assert run(db, capsys, "horse", "measure", "list", ref)["total"] == 0
    assert run(db, capsys, "horse", "flag", "list", ref, "--active-only")["total"] == 0
    assert run(db, capsys, "horse", "note", "list", ref)["total"] == 0
    assert run(db, capsys, "horse", "retire", ref, "--actor", "mgr")["status"] == "retired"


def test_cli_deceased_and_malformed_share(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "yard.db"
    ref = add_amber(db, capsys)
    dead = run(
        db,
        capsys,
        "horse",
        "deceased",
        ref,
        "--actor",
        "mgr",
        "--on",
        "2026-12-01",
        "--note",
        "colic",
    )
    assert dead["status"] == "deceased"
    code = main(
        [
            "--db",
            str(db),
            "--json",
            "horse",
            "owner",
            "set-shares",
            ref,
            "--actor",
            "mgr",
            "--share",
            "not-a-share",
        ]
    )
    capsys.readouterr()
    assert code == 2
