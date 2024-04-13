"""Stock/feed CLI end to end: JSON mirrors text, exit codes hold."""

import json
from pathlib import Path

import pytest

from hoofline.cli import main


def _run(capsys: pytest.CaptureFixture[str], db: str, *argv: str) -> dict:
    assert main(["--db", db, "--json", *argv]) == 0
    return json.loads(capsys.readouterr().out)


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, str]:
    db = str(tmp_path / "yard.db")
    item = _run(
        capsys, db, "stock", "item", "add", "--actor", "sam",
        "--name", "Oats", "--kind", "feed", "--unit", "kg",
        "--reorder-level-x100", "500",
    )
    ref = str(item["ref"])
    _run(capsys, db, "stock", "receive", ref, "--actor", "sam",
         "--qty-x100", "2000", "--unit-cost-cents", "250")
    return db, ref


def test_stock_cli_flow_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db, ref = _seeded(capsys, tmp_path)
    balance = _run(capsys, db, "stock", "on-hand", ref)
    assert balance["on_hand_x100"] == 2000
    assert balance["value_cents"] == 5000
    issued = _run(capsys, db, "stock", "issue", ref, "--actor", "sam",
                  "--qty-x100", "250", "--horse-id", "7")
    assert issued["on_hand_x100"] == 1750
    listing = _run(capsys, db, "stock", "item", "list", "--sort", "name")
    assert listing["total"] == 1
    metrics = _run(capsys, db, "stock", "metrics")
    assert metrics["movements_total"] == 2
