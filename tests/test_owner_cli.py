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
    code, out, _ = _run(db, capsys, "--json", "owner", "add", "--actor", "jo",
                        "--kind", "person", "--display-name", "Sam Reed",
                        "--email", "Sam@Example.com", "--status", "prospect")
    assert code == 0
    return str(json.loads(out)["ref"])


def test_owner_add_show_list_json(tmp_path: Path,
                                  capsys: pytest.CaptureFixture[str]) -> None:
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
