"""Facility CLI: asset to completed work, inspections, reports."""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import run_cli


def seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    asset = run_cli(capsys, db, "facility", "asset", "add", "--actor", "jo",
                    "--kind", "fencing", "--name", "North fence",
                    "--location", "Top field", "--installed-on", "2024-01-15",
                    "--purchase-cents", "500000", "--replacement-cents", "700000",
                    "--inspection-interval-days", "180")
    contractor = run_cli(capsys, db, "facility", "contractor", "add",
                         "--actor", "jo", "--name", "Fence Co",
                         "--trade", "fencing", "--email", "crew@fence.example.com",
                         "--hourly-cents", "8500",
                         "--insurance-expires-on", "2027-12-31")
    work = run_cli(capsys, db, "facility", "work", "add", "--actor", "jo",
                   "--asset", asset["ref"], "--title", "Replace rails",
                   "--due-on", "2026-02-01", "--estimated-cents", "40000")
    return db, {"asset": asset["ref"], "contractor": contractor["ref"],
                "work": work["ref"]}


def test_cli_work_flow_to_completion(capsys: pytest.CaptureFixture[str],
                                     tmp_path: Path) -> None:
    db, refs = seeded(capsys, tmp_path)
    assigned = run_cli(capsys, db, "facility", "work", "assign", "--actor", "jo",
                       refs["work"], "--contractor", refs["contractor"],
                       "--scheduled-on", "2026-01-20")
    assert assigned["status"] == "scheduled"
    started = run_cli(capsys, db, "facility", "work", "start", "--actor", "jo",
                      refs["work"], "--at", "2026-01-20T09:00:00Z")
    assert started["status"] == "in_progress"
    cost = run_cli(capsys, db, "facility", "cost", "add", "--actor", "jo",
                   "--asset", refs["asset"], "--work", refs["work"],
                   "--kind", "materials", "--amount-cents", "12500",
                   "--incurred-on", "2026-01-21", "--description", "rails")
    assert cost["contractor_ref"] == refs["contractor"]
    done = run_cli(capsys, db, "facility", "work", "complete", "--actor", "jo",
                   refs["work"], "--note", "rails replaced",
                   "--at", "2026-01-22T15:00:00Z")
    assert done["status"] == "completed" and done["actual_cents"] == 12500
    shown = run_cli(capsys, db, "facility", "asset", "show", refs["asset"])
    assert shown["status"] == "active"
