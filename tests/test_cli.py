"""CLI end to end: init, health, version, JSON, exit codes."""

import json
from pathlib import Path

import pytest

from hoofline.audit import verify_chain
from hoofline.cli import main
from hoofline.store import Store


def test_version_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip() == "hoofline 0.1.0"
    assert main(["--json", "version"]) == 0
    assert json.loads(capsys.readouterr().out) == {"version": "0.1.0"}


def test_init_then_health_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    assert main(["--db", db, "--json", "init", "--actor", "sam"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["schema_version"] == 3
    assert payload["migrations_applied"] == [1, 2, 3]
    assert main(["--db", db, "--json", "health"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert main(["--db", db, "healthcheck"]) == 0
    capsys.readouterr()


def test_init_is_idempotent_and_audited(tmp_path: Path) -> None:
    db = str(tmp_path / "yard.db")
    assert main(["--db", db, "init", "--actor", "sam"]) == 0
    assert main(["--db", db, "init", "--actor", "jo"]) == 0
    with Store(Path(db)) as store:
        rows = store.query("SELECT * FROM audit_log ORDER BY id")
        setting = store.query_one("SELECT value FROM settings WHERE key = ?", ("yard_name",))
    assert len(rows) == 2
    assert verify_chain(rows) is True
    assert setting == {"value": "Hoofline Yard"}
