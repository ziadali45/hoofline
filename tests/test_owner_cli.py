"""Owner CLI end to end: JSON mirrors text, exit codes stay stable."""

import json
from pathlib import Path

import pytest

from hoofline.cli import main


def _run(db: str, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = main(["--db", db, *argv])
    out, err = capsys.readouterr()
    return code, out, err


def _ok(db: str, capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    code, out, err = _run(db, capsys, *argv)
    assert code == 0, err
    return out


def _init(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    _ok(db, capsys, "init", "--actor", "jo")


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
    contact = (
        "--json",
        "owner",
        "contact",
        "add",
        ref,
        "--actor",
        "jo",
        "--channel",
        "email",
        "--primary",
    )
    out = _ok(db, capsys, *contact, "--value", "sam@example.com")
    assert json.loads(out)["is_primary"] is True
    code, _, err = _run(db, capsys, *contact, "--value", "two@example.com")
    assert code == 4 and "primary" in json.loads(err)["message"]
    _ok(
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
    )
    _ok(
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
    )
    _ok(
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
    )
    code, out, _ = _run(db, capsys, "--json", "owner", "show", ref)
    profile = json.loads(out)
    assert len(profile["contacts"]) == 1 and len(profile["addresses"]) == 1
    assert len(profile["emergency_contacts"]) == 1
    assert profile["notes"]["items"][0]["body"] == "prefers email"
    code, out, _ = _run(db, capsys, "owner", "note", "list", ref)
    assert code == 0 and "prefers email" in out


def test_owner_update_and_detail_list_remove(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "yard.db")
    _init(db, capsys)
    ref = _add(db, capsys)
    out = _ok(
        db,
        capsys,
        "--json",
        "owner",
        "update",
        ref,
        "--actor",
        "jo",
        "--display-name",
        "Sam R",
        "--clear-email",
    )
    assert json.loads(out)["display_name"] == "Sam R"
    assert json.loads(out)["email"] is None
    first = json.loads(
        _ok(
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
            "phone",
            "--value",
            "+442071234567",
            "--primary",
        )
    )
    second = json.loads(
        _ok(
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
            "phone",
            "--value",
            "+442071234568",
            "--no-primary",
        )
    )
    _ok(db, capsys, "owner", "contact", "set-primary", ref, str(second["id"]), "--actor", "jo")
    listed = json.loads(_ok(db, capsys, "--json", "owner", "contact", "list", ref))
    assert listed["total"] == 2 and listed["items"][0]["id"] == second["id"]
    _ok(db, capsys, "owner", "contact", "remove", ref, str(first["id"]), "--actor", "jo")
    for group in ("address", "emergency"):
        payload = json.loads(_ok(db, capsys, "--json", "owner", group, "list", ref))
        assert payload == {"items": [], "total": 0}


def test_owner_address_emergency_remove_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "yard.db")
    _init(db, capsys)
    ref = _add(db, capsys)
    addr = json.loads(
        _ok(
            db,
            capsys,
            "--json",
            "owner",
            "address",
            "add",
            ref,
            "--actor",
            "jo",
            "--label",
            "yard",
            "--line1",
            "Barn 2",
            "--city",
            "York",
            "--postcode",
            "YO1 1AA",
            "--country",
            "GB",
        )
    )
    emerg = json.loads(
        _ok(
            db,
            capsys,
            "--json",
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
        )
    )
    _ok(db, capsys, "owner", "address", "remove", ref, str(addr["id"]), "--actor", "jo")
    _ok(db, capsys, "owner", "emergency", "remove", ref, str(emerg["id"]), "--actor", "jo")
    profile = json.loads(_ok(db, capsys, "--json", "owner", "show", ref))
    assert profile["addresses"] == [] and profile["emergency_contacts"] == []
