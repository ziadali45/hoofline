"""CLI: data export/import/backup/search end to end, exit codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import cli_horse, cli_owner, run_cli
from portability_fixtures import OWNERS_CSV, write_csv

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
