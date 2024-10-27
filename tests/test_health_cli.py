"""Health CLI: pro/visit/vacc/worm/health records, JSON mirroring."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hoofline.cli import main


def run(db: str, capsys: pytest.CaptureFixture[str], *argv: str) -> dict[str, object]:
    assert main(["--db", db, "--json", *argv]) == 0
    payload: dict[str, object] = json.loads(capsys.readouterr().out)
    return payload


@pytest.fixture()
def db(tmp_path: Path) -> str:
    return str(tmp_path / "yard.db")


def add_pro(db: str, capsys: pytest.CaptureFixture[str]) -> str:
    pro = run(
        db, capsys, "pro", "add", "--actor", "jo", "--kind", "farrier",
        "--name", "Pat", "--email", "pat@example.com",
    )
    return str(pro["ref"])


def test_pro_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    ref = add_pro(db, capsys)
    shown = run(db, capsys, "pro", "show", ref)
    assert shown["name"] == "Pat" and shown["status"] == "active"
    listing = run(db, capsys, "pro", "list", "--kind", "farrier")
    assert listing["total"] == 1
    updated = run(db, capsys, "pro", "update", ref, "--actor", "jo",
                  "--phone", "+441234567890")
    assert updated["phone"] == "+441234567890"
    archived = run(db, capsys, "pro", "archive", ref, "--actor", "jo")
    assert archived["status"] == "archived"
