"""CLI: data export/import/backup/search end to end, exit codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.conftest import cli_horse, cli_owner, run_cli
from tests.portability_fixtures import OWNERS_CSV, write_csv

from hoofline.cli import main


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> str:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    cli_owner(capsys, db, "Sam Reed")
    cli_horse(capsys, db)
    return db


def test_cli_export_verify_import_search(
        capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    bundle = str(tmp_path / "yard.json")
    exported = run_cli(capsys, db, "data", "export", "--actor", "jo",
                       "--kind", "yard", "--out", bundle)
    assert exported["row_count"] == 2 and exported["kind"] == "yard"
    verified = run_cli(capsys, db, "data", "verify-bundle", bundle)
    assert verified["ok"] is True
    preview = run_cli(capsys, db, "data", "import-bundle", bundle,
                      "--actor", "jo", "--dry-run")
    assert preview["status"] == "preview" and preview["rows_skipped"] == 2
    bundles = run_cli(capsys, db, "data", "bundles")
    assert bundles["total"] == 1
    shown = run_cli(capsys, db, "data", "bundle", exported["ref"])
    assert len(shown["sections"]) == 2
    rebuilt = run_cli(capsys, db, "data", "search-rebuild", "--actor", "jo")
    assert rebuilt["entries"] == 2
    hits = run_cli(capsys, db, "data", "search", "amber")
    assert hits["total"] == 1 and hits["items"][0]["title"] == "Amber"
    metrics = run_cli(capsys, db, "data", "metrics")
    assert metrics["bundles_total"] == 1 and metrics["search_entries"] == 2


def test_cli_csv_backup_restore_health(
        capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    csv_path = write_csv(tmp_path / "owners.csv", OWNERS_CSV)
    imported = run_cli(capsys, db, "data", "import-owners", str(csv_path),
                       "--actor", "jo")
    assert imported["rows_created"] == 2
    imports = run_cli(capsys, db, "data", "imports", "--source", "csv_owners")
    assert imports["total"] == 1
    backup = str(tmp_path / "backup.db")
    record = run_cli(capsys, db, "data", "backup", "--actor", "jo",
                     "--out", backup)
    assert record["status"] == "verified"
    verified = run_cli(capsys, db, "data", "verify-backup", backup)
    assert verified["counts"]["owners"] == 3
    target = str(tmp_path / "restored.db")
    restored = run_cli(capsys, db, "data", "restore", backup, "--actor", "jo",
                       "--to", target)
    assert restored["status"] == "restored"
    backups = run_cli(capsys, db, "data", "backups")
    assert backups["total"] == 2
    run_cli(capsys, db, "data", "search-rebuild", "--actor", "jo")
    health = run_cli(capsys, db, "health")
    checks = {check["name"]: check for check in health["checks"]}
    assert checks["portability"]["status"] == "ok"
    assert health["metrics"]["portability"]["bundles_total"] == 0
    assert main(["--db", db, "metrics"]) == 0
    assert "hoofline_portability_search_entries 4" in capsys.readouterr().out


def test_cli_errors_and_text(capsys: pytest.CaptureFixture[str],
                             tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    assert main(["--db", db, "--json", "data", "verify-bundle",
                 str(tmp_path / "missing.json")]) == 3
    err = json.loads(capsys.readouterr().err)
    assert err["error"] == "not_found"
    assert main(["--db", db, "data", "search", "amber"]) == 0
    assert "total: 0" in capsys.readouterr().out
    assert main(["--db", db, "--json", "data", "bundle", "EXP-NOPE99"]) == 3
    capsys.readouterr()
