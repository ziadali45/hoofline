"""Stock/feed CLI end to end: JSON mirrors text, exit codes hold."""

import json
from pathlib import Path

import pytest

from conftest import seed_db_refs
from hoofline.cli import main


def _run(capsys: pytest.CaptureFixture[str], db: str, *argv: str) -> dict:
    assert main(["--db", db, "--json", *argv]) == 0
    return json.loads(capsys.readouterr().out)


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, str]:
    db = str(tmp_path / "yard.db")
    item = _run(
        capsys,
        db,
        "stock",
        "item",
        "add",
        "--actor",
        "sam",
        "--name",
        "Oats",
        "--kind",
        "feed",
        "--unit",
        "kg",
        "--reorder-level-x100",
        "500",
    )
    ref = str(item["ref"])
    _run(
        capsys,
        db,
        "stock",
        "receive",
        ref,
        "--actor",
        "sam",
        "--qty-x100",
        "2000",
        "--unit-cost-cents",
        "250",
    )
    seed_db_refs(db, horses=(7,))
    return db, ref


def _plan_argv(db: str, item_spec: str) -> list[str]:
    return [
        "--db",
        db,
        "--json",
        "feed",
        "plan",
        "set",
        "--actor",
        "sam",
        "--horse-id",
        "7",
        "--effective-from",
        "2026-01-01",
        "--item",
        item_spec,
    ]


def test_stock_cli_flow_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db, ref = _seeded(capsys, tmp_path)
    balance = _run(capsys, db, "stock", "on-hand", ref)
    assert balance["on_hand_x100"] == 2000
    assert balance["value_cents"] == 5000
    issued = _run(
        capsys, db, "stock", "issue", ref, "--actor", "sam", "--qty-x100", "250", "--horse-id", "7"
    )
    assert issued["on_hand_x100"] == 1750
    listing = _run(capsys, db, "stock", "item", "list", "--sort", "name")
    assert listing["total"] == 1
    metrics = _run(capsys, db, "stock", "metrics")
    assert metrics["movements_total"] == 2


def test_feed_plan_and_issue_day_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db, ref = _seeded(capsys, tmp_path)
    assert main(_plan_argv(db, f"{ref}:250:2")) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["status"] == "active"
    assert plan["items"][0]["qty_per_day_x100"] == 250
    day = _run(capsys, db, "feed", "issue-day", "--actor", "sam", "--date", "2026-01-02")
    assert day["issued_count"] == 1
    again = _run(capsys, db, "feed", "issue-day", "--actor", "sam", "--date", "2026-01-02")
    assert again["already_issued_count"] == 1
    shown = _run(capsys, db, "feed", "plan", "show", str(plan["id"]))
    assert shown["ref"] == plan["ref"]


def test_stock_cli_text_mirrors_json_fields(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db, ref = _seeded(capsys, tmp_path)
    assert main(["--db", db, "stock", "on-hand", ref]) == 0
    text = capsys.readouterr().out
    assert f"ref: {ref}" in text
    assert "on_hand_x100: 2000" in text
    assert "value_cents: 5000" in text
    assert "needs_reorder: False" in text


def test_stock_cli_error_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db, ref = _seeded(capsys, tmp_path)
    code = main(
        ["--db", db, "--json", "stock", "issue", ref, "--actor", "sam", "--qty-x100", "99999"]
    )
    assert code == 4
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "conflict"
    code = main(["--db", db, "--json", "stock", "on-hand", "STK-NOPE99"])
    assert code == 3
    capsys.readouterr()
    code = main(_plan_argv(db, "bogus"))
    assert code == 2
    capsys.readouterr()


def test_remaining_stock_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db, ref = _seeded(capsys, tmp_path)
    shown = _run(capsys, db, "stock", "item", "show", ref)
    assert shown["name"] == "Oats"
    wasted = _run(
        capsys,
        db,
        "stock",
        "waste",
        ref,
        "--actor",
        "sam",
        "--qty-x100",
        "100",
        "--note",
        "mould",
    )
    assert wasted["on_hand_x100"] == 1900
    adjusted = _run(
        capsys,
        db,
        "stock",
        "adjust",
        ref,
        "--actor",
        "sam",
        "--delta-x100",
        "-400",
        "--note",
        "spillage",
    )
    assert adjusted["on_hand_x100"] == 1500
    counted = _run(
        capsys,
        db,
        "stock",
        "count",
        ref,
        "--actor",
        "sam",
        "--counted-qty-x100",
        "500",
    )
    assert counted["variance_x100"] == -1000
    counts = _run(capsys, db, "stock", "counts", ref)
    assert counts["total"] == 1
    reorder = _run(capsys, db, "stock", "reorder")
    assert [i["ref"] for i in reorder["items"]] == [ref]
    movements = _run(capsys, db, "stock", "movements", ref, "--kind", "adjustment")
    assert movements["total"] == 2
    stopped = _run(capsys, db, "stock", "item", "discontinue", ref, "--actor", "sam")
    assert stopped["status"] == "discontinued"


def test_plan_create_activate_list_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db, ref = _seeded(capsys, tmp_path)
    draft = _run(
        capsys,
        db,
        "feed",
        "plan",
        "create",
        "--actor",
        "sam",
        "--horse-id",
        "7",
        "--effective-from",
        "2026-01-01",
        "--item",
        f"{ref}:100:1",
    )
    assert draft["status"] == "draft"
    active = _run(
        capsys,
        db,
        "feed",
        "plan",
        "activate",
        str(draft["id"]),
        "--actor",
        "sam",
    )
    assert active["status"] == "active"
    listed = _run(capsys, db, "feed", "plan", "list", "--status", "active")
    assert listed["total"] == 1
