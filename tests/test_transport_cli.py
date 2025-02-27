"""Transport CLI: vehicle/hire-box/transport end to end, JSON mirror."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import run_cli

from hoofline.cli import main


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    owner = run_cli(capsys, db, "owner", "add", "--actor", "jo", "--kind", "person",
                    "--display-name", "Ana Ruiz", "--status", "active")
    horse = run_cli(capsys, db, "horse", "add", "--actor", "jo", "--name", "Amber",
                    "--breed", "Arabian", "--sex", "mare",
                    "--birth-date", "2020-05-01", "--colour", "bay",
                    "--height-cm", "152", "--status", "resident")
    vehicle = run_cli(capsys, db, "vehicle", "add", "--actor", "jo",
                      "--name", "Big Lorry", "--kind", "lorry",
                      "--capacity-horses", "4", "--plate", "AB123",
                      "--base-cents", "5000", "--per-km-cents", "80")
    box = run_cli(capsys, db, "hire-box", "add", "--actor", "jo",
                  "--name", "Travelling Box 1", "--capacity-horses", "2",
                  "--daily-cents", "1500")
    refs = {"owner": owner["ref"], "horse": horse["ref"],
            "vehicle": vehicle["ref"], "box": box["ref"]}
    return db, refs


def _book(capsys: pytest.CaptureFixture[str], db: str, refs: dict) -> dict:
    return run_cli(
        capsys, db, "transport", "book", "--actor", "jo",
        "--vehicle", refs["vehicle"], "--owner", refs["owner"],
        "--starts-at", "2027-02-01T08:00:00Z", "--ends-at", "2027-02-01T18:00:00Z",
        "--purpose", "show", "--horse", refs["horse"],
        "--external-driver", "Rita Fox", "--hire-box", refs["box"],
    )


def test_cli_vehicle_and_box(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = _seeded(capsys, tmp_path)
    shown = run_cli(capsys, db, "vehicle", "show", refs["vehicle"])
    assert shown["plate"] == "AB123"
    listing = run_cli(capsys, db, "vehicle", "list", "--kind", "lorry")
    assert listing["total"] == 1
    boxes = run_cli(capsys, db, "hire-box", "list", "--status", "available")
    assert boxes["total"] == 1
    rated = run_cli(capsys, db, "hire-box", "rate", refs["box"],
                    "--actor", "jo", "--daily-cents", "2000")
    assert rated["daily_cents"] == 2000
