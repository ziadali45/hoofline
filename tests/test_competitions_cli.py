"""Competition CLI: full show flow, text/JSON parity, error codes."""

from pathlib import Path

import pytest

from competition_fixtures import eligible_horse
from conftest import make_owner, run_cli
from hoofline.cli import main
from hoofline.schema import apply_migrations
from hoofline.store import Store


def seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    """Owner/horse seeded via services; competition via the CLI."""
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    with Store(Path(db)) as store:
        apply_migrations(store)
        owner, horse = make_owner(store), eligible_horse(store)
    argv = ["competition", "create", "--actor", "jo", "--name", "Spring Show"]
    argv += ["--venue", "Main Arena", "--starts-on", "2027-05-10"]
    argv += ["--ends-on", "2027-05-11", "--entries-close-on", "2027-05-01"]
    comp = run_cli(capsys, db, *argv)
    argv = ["class", "add", comp["ref"], "--actor", "jo", "--code", "DRESSAGE"]
    argv += ["--name", "Novice", "--entry-fee-cents", "2500", "--max-entries", "2"]
    run_cli(capsys, db, *argv)
    run_cli(capsys, db, "competition", "open", comp["ref"], "--actor", "jo")
    refs = {"owner": owner["ref"], "horse": horse["ref"], "competition": comp["ref"]}
    return db, refs


def test_cli_full_show_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = seeded(capsys, tmp_path)
    argv = ["entry", "add", refs["competition"], "--actor", "jo", "--class", "DRESSAGE"]
    argv += ["--horse", refs["horse"], "--rider-name", "Sam Reed"]
    argv += ["--owner", refs["owner"], "--today", "2027-04-15"]
    entry = run_cli(capsys, db, *argv)
    assert (entry["status"], entry["fee_cents"]) == ("entered", 2500)
    fees = run_cli(capsys, db, "competition", "fees", refs["competition"])
    assert (fees["gross_cents"], fees["net_cents"]) == (2500, 2500)
    run_cli(capsys, db, "competition", "close", refs["competition"], "--actor", "jo")
    run_cli(
        capsys,
        db,
        "competition",
        "start",
        refs["competition"],
        "--actor",
        "jo",
        "--today",
        "2027-05-10",
    )
    run_cli(capsys, db, "entry", "start", entry["ref"], "--actor", "jo")
    argv = ["result", "record", entry["ref"], "--actor", "jo", "--outcome", "placed"]
    argv += ["--placing", "1", "--score-x100", "6850", "--prize-cents", "10000"]
    result = run_cli(capsys, db, *argv)
    assert (result["placing"], result["prize_cents"]) == (1, 10000)
    run_cli(capsys, db, "competition", "finish", refs["competition"], "--actor", "jo")
    listing = run_cli(capsys, db, "result", "list", "--competition", refs["competition"])
    assert listing["total"] == 1
    metrics = run_cli(capsys, db, "competition", "metrics")
    assert metrics["entries_total"] == 1


def test_cli_text_output_mirrors_json_fields(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db, refs = seeded(capsys, tmp_path)
    assert main(["--db", db, "competition", "show", refs["competition"]]) == 0
    text = capsys.readouterr().out
    assert f"ref: {refs['competition']}" in text
    assert "status: open" in text
    assert "entries_close_on: 2027-05-01" in text


def test_cli_error_exit_codes(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = seeded(capsys, tmp_path)
    argv = ["--db", db, "--json", "competition", "show", "CMP-NOPE99"]
    assert main(argv) == 3
    assert "not_found" in capsys.readouterr().err
    argv = ["--db", db, "--json", "competition", "finish", refs["competition"]]
    assert main([*argv, "--actor", "jo"]) == 4
    assert "conflict" in capsys.readouterr().err
    argv = ["--db", db, "--json", "entry", "list", "--status", "entered", "--sort", "bogus"]
    assert main(argv) == 2
    assert "validation_error" in capsys.readouterr().err


def test_cli_class_and_entry_commands(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db, refs = seeded(capsys, tmp_path)
    comp = refs["competition"]
    classes = run_cli(capsys, db, "class", "list", comp)
    assert classes["total"] == 1
    shown = run_cli(capsys, db, "class", "show", comp, "DRESSAGE")
    assert shown["places_left"] == 2
    repriced = run_cli(
        capsys,
        db,
        "class",
        "set-fee",
        comp,
        "DRESSAGE",
        "--actor",
        "jo",
        "--entry-fee-cents",
        "3000",
    )
    assert repriced["entry_fee_cents"] == 3000
    resized = run_cli(
        capsys, db, "class", "set-capacity", comp, "DRESSAGE", "--actor", "jo", "--max-entries", "5"
    )
    assert resized["max_entries"] == 5
    argv = ["entry", "add", comp, "--actor", "jo", "--class", "DRESSAGE"]
    argv += ["--horse", refs["horse"], "--rider-name", "Sam Reed"]
    argv += ["--owner", refs["owner"], "--today", "2027-04-15"]
    entry = run_cli(capsys, db, *argv)
    assert run_cli(capsys, db, "entry", "show", entry["ref"])["fee_cents"] == 3000
    assert run_cli(capsys, db, "entry", "list", "--competition", comp)["total"] == 1
    fee = run_cli(capsys, db, "entry", "fee", entry["ref"])
    assert fee["amount_cents"] == 3000
    withdrawn = run_cli(
        capsys,
        db,
        "entry",
        "withdraw",
        entry["ref"],
        "--actor",
        "jo",
        "--today",
        "2027-05-02",
        "--reason",
        "lame",
    )
    assert withdrawn["refund_cents"] == 1500
    listing = run_cli(capsys, db, "competition", "list", "--status", "open")
    assert listing["total"] == 1
    cancelled = run_cli(
        capsys, db, "competition", "cancel", comp, "--actor", "jo", "--today", "2027-05-03"
    )
    assert cancelled["status"] == "cancelled"
