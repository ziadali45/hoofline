"""Billing CLI end to end: JSON mirrors text, exit codes hold."""

from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest

from hoofline.cli import main


def _run(capsys: pytest.CaptureFixture[str], db: str, command: str) -> dict:
    assert main(["--db", db, "--json", *shlex.split(command)]) == 0
    return json.loads(capsys.readouterr().out)


def _seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> str:
    db = str(tmp_path / "yard.db")
    _run(capsys, db, "init --actor sam")
    owner = _run(
        capsys,
        db,
        "owner add --actor sam --kind person --display-name 'Sam Reed' --status active",
    )
    assert owner["id"] == 1
    _run(capsys, db, "billing setting set billing_terms_days --actor sam --value 14")
    return db


def test_price_cli_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    price = _run(
        capsys,
        db,
        "price set --actor sam --code FULL-LIVERY --description 'Full livery'"
        " --unit-cents 45000 --tax-bp 1000 --effective-from 2027-01-01",
    )
    assert price["unit_cents"] == 45000 and price["active"] is True
    shown = _run(capsys, db, "price show FULL-LIVERY --on 2027-02-01")
    assert shown["code"] == "FULL-LIVERY"
    listing = _run(capsys, db, "price list --active true")
    assert listing["total"] == 1
    retired = _run(
        capsys,
        db,
        "price deactivate FULL-LIVERY --actor sam --effective-from 2027-01-01",
    )
    assert retired["active"] is False
    assert main(["--db", db, "--json", "price", "show", "FULL-LIVERY", "--on", "2027-02-01"]) == 3
    capsys.readouterr()


def test_invoice_payment_cli_flow(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    invoice = _run(
        capsys,
        db,
        "invoice generate --actor sam --owner-id 1 --contract-id 7"
        " --period-start 2028-02-01 --period-end 2028-03-01"
        " --monthly-cents 29000 --tax-bp 1000",
    )
    ref = str(invoice["ref"])
    assert invoice["total_cents"] == 31900
    again = _run(
        capsys,
        db,
        "invoice generate --actor sam --owner-id 1 --contract-id 7"
        " --period-start 2028-02-01 --period-end 2028-03-01 --monthly-cents 29000",
    )
    assert again["already_generated"] is True and again["ref"] == ref
    issued = _run(capsys, db, f"invoice issue {ref} --actor sam --issued-on 2028-02-01")
    assert issued["due_on"] == "2028-02-15"  # terms from the setting
    result = _run(
        capsys,
        db,
        f"payment record {ref} --actor sam --amount-cents 31900"
        " --method card --received-on 2028-02-10",
    )
    assert result["invoice"]["status"] == "paid"
    pay_ref = str(result["payment"]["ref"])
    cleared = _run(capsys, db, f"payment clear {pay_ref} --actor sam --cleared-on 2028-02-11")
    assert cleared["status"] == "cleared"
    shown = _run(capsys, db, f"invoice show {ref}")
    assert shown["balance_cents"] == 0
    listing = _run(capsys, db, "invoice list --owner-id 1 --status paid")
    assert listing["total"] == 1
    payments = _run(capsys, db, f"payment list --invoice-ref {ref}")
    assert payments["total"] == 1


def test_manual_invoice_credit_and_statement_cli(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = _seeded(capsys, tmp_path)
    invoice = _run(
        capsys,
        db,
        "invoice create --actor sam --owner-id 1"
        " --period-start 2027-02-01 --period-end 2027-03-01"
        " --line LIVERY:100:10000:0:0:February",
    )
    ref = str(invoice["ref"])
    _run(capsys, db, f"invoice issue {ref} --actor sam --issued-on 2027-02-01")
    credit = _run(
        capsys,
        db,
        "credit issue --actor sam --owner-id 1 --amount-cents 4000"
        " --reason goodwill --issued-on 2027-02-03",
    )
    applied = _run(
        capsys,
        db,
        f"credit apply {credit['ref']} {ref} --actor sam"
        " --amount-cents 4000 --applied-on 2027-02-04",
    )
    assert applied["status"] == "applied"
    shown_credit = _run(capsys, db, f"credit show {credit['ref']}")
    assert len(shown_credit["allocations"]) == 1
    assert _run(capsys, db, "credit list --owner-id 1")["total"] == 1
    statement = _run(capsys, db, "billing statement --owner-id 1")
    assert statement["balance_cents"] == 6000
    assert statement["net_balance_cents"] == 6000
    metrics = _run(capsys, db, "billing metrics")
    assert metrics["outstanding_cents"] == 6000
    settings = _run(capsys, db, "billing setting show")
    assert settings["billing_terms_days"] == 14


def test_overdue_late_fee_and_void_cli(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    invoice = _run(
        capsys,
        db,
        "invoice create --actor sam --owner-id 1"
        " --period-start 2027-02-01 --period-end 2027-03-01"
        " --line LIVERY:100:10000:0:0:February",
    )
    ref = str(invoice["ref"])
    _run(capsys, db, f"invoice issue {ref} --actor sam --issued-on 2027-02-01")
    swept = _run(capsys, db, "billing overdue-sweep --actor sam --as-of 2027-02-16")
    assert swept["moved_to_overdue"] == [ref]
    late = _run(capsys, db, "billing late-fees --actor sam --as-of 2027-03-20 --bp 500")
    assert len(late["created"]) == 1
    assert late["created"][0]["total_cents"] == 1000
    draft = _run(
        capsys,
        db,
        "invoice create --actor sam --owner-id 1"
        " --period-start 2027-03-01 --period-end 2027-04-01"
        " --line LIVERY:100:5000:0:0:March",
    )
    voided = _run(
        capsys,
        db,
        f"invoice void {draft['ref']} --actor sam --reason error --voided-on 2027-03-02",
    )
    assert voided["status"] == "void"


def test_billing_cli_text_mirror_and_errors(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    db = _seeded(capsys, tmp_path)
    assert main(["--db", db, "billing", "metrics"]) == 0
    text = capsys.readouterr().out
    assert "outstanding_cents: 0" in text
    assert main(["--db", db, "--json", "invoice", "show", "INV-NOPE99"]) == 3
    capsys.readouterr()
    bad_line = main(
        [
            "--db",
            db,
            "--json",
            "invoice",
            "create",
            "--actor",
            "sam",
            "--owner-id",
            "1",
            "--period-start",
            "2027-02-01",
            "--period-end",
            "2027-03-01",
            "--line",
            "BROKEN",
        ]
    )
    assert bad_line == 2
    capsys.readouterr()
    blank_actor = main(
        [
            "--db",
            db,
            "--json",
            "price",
            "set",
            "--actor",
            " ",
            "--code",
            "HAY",
            "--description",
            "Hay",
            "--unit-cents",
            "1",
            "--tax-bp",
            "0",
            "--effective-from",
            "2027-01-01",
        ]
    )
    assert blank_actor == 2
    capsys.readouterr()


def test_add_line_and_bounce_cli(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    db = _seeded(capsys, tmp_path)
    _run(
        capsys,
        db,
        "price set --actor sam --code HAY --description Hay"
        " --unit-cents 1200 --tax-bp 0 --effective-from 2027-01-01",
    )
    invoice = _run(
        capsys,
        db,
        "invoice create --actor sam --owner-id 1"
        " --period-start 2027-02-01 --period-end 2027-03-01"
        " --line LIVERY:100:10000:0:0:February",
    )
    ref = str(invoice["ref"])
    updated = _run(
        capsys,
        db,
        f"invoice add-line {ref} --actor sam --code EXTRAS"
        " --description Extras --qty-x100 100 --unit-cents 500",
    )
    assert updated["total_cents"] == 10500
    updated = _run(
        capsys,
        db,
        f"invoice add-price-line {ref} --actor sam --code HAY --qty-x100 100 --on 2027-02-10",
    )
    assert updated["total_cents"] == 11700
    _run(capsys, db, f"invoice issue {ref} --actor sam --issued-on 2027-02-01")
    result = _run(
        capsys,
        db,
        f"payment record {ref} --actor sam --amount-cents 11700"
        " --method cheque --received-on 2027-02-05",
    )
    pay_ref = str(result["payment"]["ref"])
    assert _run(capsys, db, f"payment show {pay_ref}")["status"] == "recorded"
    _run(capsys, db, f"payment clear {pay_ref} --actor sam --cleared-on 2027-02-07")
    bounced = _run(
        capsys,
        db,
        f"payment bounce {pay_ref} --actor sam --bounced-on 2027-02-09"
        " --reason 'insufficient funds'",
    )
    assert bounced["status"] == "bounced"
    assert _run(capsys, db, f"invoice show {ref}")["balance_cents"] == 11700
