"""Contract CLI end to end: JSON mirrors text, exit codes hold."""

import json
from pathlib import Path

import pytest
from tests.livery_fixtures import seed

from hoofline.cli import main
from hoofline.schema import apply_migrations
from hoofline.store import Store


def run(capsys: pytest.CaptureFixture[str], db: str, *argv: str) -> dict:
    assert main(["--db", db, "--json", *argv]) == 0
    return json.loads(capsys.readouterr().out)


def cmd(capsys: pytest.CaptureFixture[str], db: str, command: str, *argv: str) -> dict:
    """Run a contract subcommand given as one space-joined string."""
    return run(capsys, db, "contract", *command.split(), *argv)


def seeded(tmp_path: Path) -> tuple[str, str, str]:
    db = str(tmp_path / "yard.db")
    with Store(Path(db)) as store:
        apply_migrations(store)
        horse_ref, owner_ref, _ = seed(store)
    return db, horse_ref, owner_ref


def create(capsys: pytest.CaptureFixture[str], db: str, horse: str, owner: str) -> str:
    payload = run(
        capsys,
        db,
        "contract",
        "create",
        "--actor",
        "jo",
        "--horse",
        horse,
        "--owner",
        owner,
        "--package",
        "full",
        "--monthly-cents",
        "65000",
        "--starts-on",
        "2026-01-01",
        "--notice-days",
        "30",
    )
    return str(payload["ref"])


def test_contract_cli_flow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db, horse, owner = seeded(tmp_path)
    ref = create(capsys, db, horse, owner)
    active = run(capsys, db, "contract", "activate", ref, "--actor", "jo")
    assert active["status"] == "active" and active["billable"] is True
    service = run(
        capsys,
        db,
        "contract",
        "service",
        "add",
        ref,
        "--actor",
        "jo",
        "--code",
        "CLIP",
        "--description",
        "Clipping",
        "--qty",
        "1",
        "--unit-cents",
        "2500",
        "--effective-from",
        "2026-01-01",
    )
    assert service["monthly_cents"] == 2500
    deposit = run(
        capsys,
        db,
        "contract",
        "deposit",
        "hold",
        ref,
        "--actor",
        "jo",
        "--amount-cents",
        "100000",
        "--held-on",
        "2026-01-01",
    )
    assert deposit["returnable_cents"] == 100000
    charge = run(
        capsys, db, "contract", "charge", ref, "--from", "2026-01-01", "--to", "2026-02-01"
    )
    assert charge["total_cents"] == 65000
    metrics = run(capsys, db, "contract", "metrics")
    assert metrics["monthly_total_cents"] == 67500
    listing = run(capsys, db, "contract", "list", "--status", "active")
    assert listing["total"] == 1


def test_contract_cli_text_and_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db, horse, owner = seeded(tmp_path)
    ref = create(capsys, db, horse, owner)
    assert main(["--db", db, "contract", "show", ref]) == 0
    text = capsys.readouterr().out
    assert f"ref: {ref}" in text and "monthly_cents: 65000" in text
    assert main(["--db", db, "--json", "contract", "show", "CON-NOPE99"]) == 3
    error = json.loads(capsys.readouterr().err)
    assert error["error"] == "not_found"
    code = main(["--db", db, "--json", "contract", "activate", ref, "--actor", "  "])
    assert code == 2
    capsys.readouterr()
    run(capsys, db, "contract", "activate", ref, "--actor", "jo")
    code = main(["--db", db, "--json", "contract", "cancel", ref, "--actor", "jo", "--reason", "x"])
    assert code == 4
    capsys.readouterr()


def test_contract_cli_change_notice_document(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db, horse, owner = seeded(tmp_path)
    ref = create(capsys, db, horse, owner)
    run(capsys, db, "contract", "activate", ref, "--actor", "jo")
    changed = run(
        capsys,
        db,
        "contract",
        "change",
        ref,
        "--actor",
        "jo",
        "--field",
        "package",
        "--value",
        "part",
        "--effective-on",
        "2026-01-01",
        "--reason",
        "owner request",
    )
    assert changed["status"] in ("applied", "pending")
    doc = run(
        capsys,
        db,
        "contract",
        "document",
        "add",
        ref,
        "--actor",
        "jo",
        "--kind",
        "signed_contract",
        "--title",
        "Agreement",
        "--location",
        "files/a.pdf",
    )
    assert doc["status"] == "recorded"
    notice = run(
        capsys, db, "contract", "notice", ref, "--actor", "jo", "--termination-on", "2999-01-01"
    )
    assert notice["status"] == "notice"
    changes = run(capsys, db, "contract", "changes", "list", ref)
    assert changes["total"] == 1


def test_contract_cli_remaining_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db, horse, owner = seeded(tmp_path)
    ref = create(capsys, db, horse, owner)
    cmd(capsys, db, "activate", ref, "--actor", "jo")
    suspended = cmd(capsys, db, "suspend", ref, "--actor", "jo", "--reason", "away")
    assert suspended["billable"] is False
    assert cmd(capsys, db, "resume", ref, "--actor", "jo")["billable"]
    cmd(
        capsys,
        db,
        "service add",
        ref,
        "--actor",
        "jo",
        "--code",
        "CLIP",
        "--description",
        "Clipping",
        "--qty",
        "1",
        "--unit-cents",
        "2500",
        "--effective-from",
        "2026-01-01",
    )
    removed = cmd(
        capsys,
        db,
        "service remove",
        ref,
        "--actor",
        "jo",
        "--code",
        "CLIP",
        "--effective-to",
        "2026-02-01",
    )
    assert removed["status"] == "removed"
    assert cmd(capsys, db, "service list", ref)["total"] == 1
    deposit = cmd(
        capsys,
        db,
        "deposit hold",
        ref,
        "--actor",
        "jo",
        "--amount-cents",
        "10000",
        "--held-on",
        "2026-01-01",
    )
    deposit_id = str(deposit["id"])
    cmd(
        capsys,
        db,
        "deposit deduct",
        deposit_id,
        "--actor",
        "jo",
        "--code",
        "DAMAGE",
        "--description",
        "Rail",
        "--amount-cents",
        "1000",
        "--deducted-on",
        "2026-01-02",
    )
    returned = cmd(
        capsys,
        db,
        "deposit return",
        deposit_id,
        "--actor",
        "jo",
        "--amount-cents",
        "9000",
        "--returned-on",
        "2026-01-03",
    )
    assert returned["status"] == "returned"
    assert cmd(capsys, db, "deposit list", ref)["total"] == 1


def test_contract_cli_document_apply_end(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from datetime import date

    db, horse, owner = seeded(tmp_path)
    ref = create(capsys, db, horse, owner)
    run(capsys, db, "contract", "activate", ref, "--actor", "jo")
    doc = run(
        capsys, db, "contract", "document", "add", ref, "--actor", "jo",
        "--kind", "other", "--title", "Note", "--location", "files/n.pdf",
    )
    run(
        capsys, db, "contract", "document", "void", str(doc["id"]),
        "--actor", "jo", "--reason", "wrong file",
    )
    assert run(capsys, db, "contract", "document", "list", ref)["total"] == 1
    applied = run(
        capsys, db, "contract", "changes", "apply-due", "--actor", "jo",
        "--as-of", "2026-01-01",
    )
    assert applied["applied_count"] == 0
    today = date.today().isoformat()
    run(
        capsys, db, "contract", "notice", ref, "--actor", "jo",
        "--termination-on", today, "--waive-notice", "--reason", "sold",
    )
    ended = run(
        capsys, db, "contract", "end", ref, "--actor", "jo", "--ended-on", today
    )
    assert ended["status"] == "ended"
    cancelled_ref = create(capsys, db, horse, owner)
    cancelled = run(
        capsys, db, "contract", "cancel", cancelled_ref, "--actor", "jo",
        "--reason", "changed mind",
    )
    assert cancelled["status"] == "cancelled"
