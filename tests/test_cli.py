"""CLI end to end: init, health, version, JSON, exit codes."""

import json
from pathlib import Path

import pytest

from hoofline.cli import main
from hoofline.schema import MIGRATIONS
from hoofline.store import Store, verify_chain


def _init(db: str, actor: str = "sam") -> None:
    assert main(["--db", db, "init", "--actor", actor]) == 0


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
    assert payload["schema_version"] == 109
    assert payload["schema_version"] == MIGRATIONS[-1].version
    assert payload["migrations_applied"] == [migration.version for migration in MIGRATIONS]
    assert main(["--db", db, "--json", "health"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert main(["--db", db, "healthcheck"]) == 0
    capsys.readouterr()


def test_init_is_idempotent_and_audited(tmp_path: Path) -> None:
    db = str(tmp_path / "yard.db")
    _init(db)
    _init(db, "jo")
    with Store(Path(db)) as store:
        rows = store.query("SELECT * FROM audit_log ORDER BY id")
        setting = store.query_one("SELECT value FROM settings WHERE key = ?", ("yard_name",))
    assert len(rows) == 2
    assert verify_chain(rows) is True
    assert setting == {"value": "Hoofline Yard"}


def test_missing_db_config_exit_7(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("HOOFLINE_DB", raising=False)
    assert main(["--json", "health"]) == 7
    err = json.loads(capsys.readouterr().err)
    assert err["error"] == "config_error"
    assert err["exit_code"] == 7


def test_blank_actor_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "yard.db")
    assert main(["--db", db, "init", "--actor", "  "]) == 2
    assert "validation_error" in capsys.readouterr().err


def test_healthcheck_uninitialized_exit_6(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "fresh.db")
    assert main(["--db", db, "health"]) == 0
    assert "NOT OK" in capsys.readouterr().out
    assert main(["--db", db, "healthcheck"]) == 6
    capsys.readouterr()


def test_audit_tamper_breaks_chain(tmp_path: Path) -> None:
    db = str(tmp_path / "yard.db")
    _init(db)
    with Store(Path(db)) as store:
        rows = store.query("SELECT * FROM audit_log ORDER BY id")
    rows[0]["actor"] = "mallory"
    assert verify_chain(rows) is False
