"""Access CLI end-to-end: bootstrap, guard denial, reports, dq, audit."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import run_cli
from hoofline.cli import main


def _yard(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> str:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "boot")
    run_cli(capsys, db, "user", "add", "joh", "--actor", "boot",
            "--display-name", "Jo Hart", "--role", "owner")  # fmt: skip
    run_cli(capsys, db, "user", "add", "vic", "--actor", "joh",
            "--display-name", "Vic", "--role", "viewer")  # fmt: skip
    run_cli(capsys, db, "user", "add", "sam", "--actor", "joh",
            "--display-name", "Sam", "--role", "staff")  # fmt: skip
    return db


def test_bootstrap_then_guard_enforces(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _yard(capsys, tmp_path)
    users = run_cli(capsys, db, "user", "list")
    assert users["total"] == 3
    check = run_cli(capsys, db, "perm", "check", "vic", "horse.create")
    assert check["allowed"] is False
    # Viewer write is denied by the guard, exit 5, and audited.
    code = main(["--db", db, "--json", "owner", "add", "--actor", "vic",
                 "--kind", "person", "--display-name", "Nope", "--status", "active"])  # fmt: skip
    assert code == 5
    err = json.loads(capsys.readouterr().err)
    assert err["error"] == "permission_denied"
    denied = run_cli(capsys, db, "audit", "list", "--action", "auth.denied")
    assert denied["total"] == 1
    # Staff cannot manage users; owner can.
    assert main(["--db", db, "user", "add", "eve", "--actor", "sam",
                 "--display-name", "Eve", "--role", "staff"]) == 5  # fmt: skip
    capsys.readouterr()
    created = run_cli(capsys, db, "owner", "add", "--actor", "sam", "--kind", "person",
                      "--display-name", "Sam Reed", "--status", "active")  # fmt: skip
    assert created["display_name"] == "Sam Reed"


def test_report_dq_audit_cli(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _yard(capsys, tmp_path)
    report = run_cli(capsys, db, "report", "occupancy",
                     "--from", "2026-01-01", "--to", "2026-01-31")  # fmt: skip
    assert report["kind"] == "occupancy" and report["value_bp"] is None
    saved = run_cli(capsys, db, "report", "arrears", "--today", "2026-01-31",
                    "--save", "--actor", "joh")  # fmt: skip
    assert str(saved["snapshot_ref"]).startswith("RPT-")
    snapshots = run_cli(capsys, db, "report", "snapshots")
    assert snapshots["total"] == 1
    dq = run_cli(capsys, db, "dq", "run", "--actor", "sam", "--today", "2026-01-31")
    assert dq["total"] == 0
    assert run_cli(capsys, db, "audit", "verify")["ok"] is True
    exported = run_cli(capsys, db, "audit", "export", "--actor", "joh",
                       "--entity-type", "user")  # fmt: skip
    assert exported["rows"] == 3
    # Viewer may read reports but may not save snapshots.
    assert main(["--db", db, "report", "arrears", "--today", "2026-01-31",
                 "--save", "--actor", "vic"]) == 5  # fmt: skip
    capsys.readouterr()
