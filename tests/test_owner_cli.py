"""Owner CLI end to end: JSON mirrors text, exit codes stay stable."""

import json
from pathlib import Path

import pytest

from hoofline.cli import main


def _run(db: str, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = main(["--db", db, *argv])
    out, err = capsys.readouterr()
    return code, out, err


def _init(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(db, capsys, "init", "--actor", "jo")[0] == 0


def _add(db: str, capsys: pytest.CaptureFixture[str]) -> str:
    code, out, _ = _run(
        db,
        capsys,
        "--json",
        "owner",
        "add",
        "--actor",
        "jo",
        "--kind",
        "person",
        "--display-name",
        "Sam Reed",
        "--email",
        "Sam@Example.com",
        "--status",
        "prospect",
    )
    assert code == 0
    return str(json.loads(out)["ref"])


def test_owner_add_show_list_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    _init(db, capsys)
    ref = _add(db, capsys)
    code, out, _ = _run(db, capsys, "--json", "owner", "show", ref)
    profile = json.loads(out)
    assert code == 0 and profile["email"] == "sam@example.com"
    assert profile["contacts"] == [] and profile["notes"]["total"] == 0
    code, out, _ = _run(db, capsys, "owner", "list", "--status", "prospect")
    assert code == 0 and ref in out and "Sam Reed" in out
    code, out, _ = _run(db, capsys, "--json", "owner", "list", "--sort=-ref")
    assert json.loads(out)["total"] == 1


def test_owner_transitions_and_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    _init(db, capsys)
    ref = _add(db, capsys)
    code, _, err = _run(db, capsys, "--json", "owner", "suspend", ref, "--actor", "jo")
    assert code == 4 and json.loads(err)["error"] == "conflict"
    assert _run(db, capsys, "owner", "activate", ref, "--actor", "jo")[0] == 0
    assert _run(db, capsys, "owner", "suspend", ref, "--actor", "jo", "--reason", "late")[0] == 0
    assert _run(db, capsys, "owner", "reactivate", ref, "--actor", "jo")[0] == 0
    assert _run(db, capsys, "owner", "archive", ref, "--actor", "jo")[0] == 0
    code, _, err = _run(db, capsys, "--json", "owner", "show", "OWN-ABC123")
    assert code == 3 and json.loads(err)["error"] == "not_found"
    code, _, _ = _run(db, capsys, "owner", "update", ref, "--actor", " ", "--display-name", "X")
    assert code == 2


def test_owner_before_init_is_storage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "fresh.db")
    code, _, err = _run(db, capsys, "--json", "owner", "list")
    assert code == 6 and "run init" in json.loads(err)["message"]


def test_owner_detail_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    _init(db, capsys)
    ref = _add(db, capsys)
    code, out, _ = _run(
        db,
        capsys,
        "--json",
        "owner",
        "contact",
        "add",
        ref,
        "--actor",
        "jo",
        "--channel",
        "email",
        "--value",
        "sam@example.com",
        "--primary",
    )
    assert code == 0 and json.loads(out)["is_primary"] is True
    code, _, err = _run(
        db,
        capsys,
        "--json",
        "owner",
        "contact",
        "add",
        ref,
        "--actor",
        "jo",
        "--channel",
        "email",
        "--value",
        "two@example.com",
        "--primary",
    )
    assert code == 4 and "primary" in json.loads(err)["message"]
    assert (
        _run(
            db,
            capsys,
            "owner",
            "address",
            "add",
            ref,
            "--actor",
            "jo",
            "--label",
            "home",
            "--line1",
            "1 Lane",
            "--city",
            "York",
            "--postcode",
            "YO1 1AA",
            "--country",
            "GB",
        )[0]
        == 0
    )
    assert (
        _run(
            db,
            capsys,
            "owner",
            "emergency",
            "add",
            ref,
            "--actor",
            "jo",
            "--name",
            "Kim",
            "--relation",
            "sister",
            "--phone",
            "+442071234569",
            "--priority",
            "1",
        )[0]
        == 0
    )
    assert (
        _run(
            db,
            capsys,
            "owner",
            "note",
            "add",
            ref,
            "--actor",
            "jo",
            "--body",
            "prefers email",
            "--no-pinned",
        )[0]
        == 0
    )
    code, out, _ = _run(db, capsys, "--json", "owner", "show", ref)
    profile = json.loads(out)
    assert len(profile["contacts"]) == 1 and len(profile["addresses"]) == 1
    assert len(profile["emergency_contacts"]) == 1
    assert profile["notes"]["items"][0]["body"] == "prefers email"
    code, out, _ = _run(db, capsys, "owner", "note", "list", ref)
    assert code == 0 and "prefers email" in out
