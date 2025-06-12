"""Shared test fixtures: tools on path, initialized yard database."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from hoofline import arena, lesson, rota
from hoofline.cli import main
from hoofline.horses import add_horse
from hoofline.owners import add_owner
from hoofline.schema import apply_migrations
from hoofline.store import Store


def make_owner(store: Store, name: str = "Sam Reed", **over: object) -> dict[str, object]:
    """Create an active person owner, overriding fields as needed."""
    args: dict[str, object] = {
        "actor": "jo",
        "kind": "person",
        "display_name": name,
        "legal_name": None,
        "email": None,
        "phone": None,
        "status": "active",
    }
    args.update(over)
    return add_owner(store, **args)  # type: ignore[arg-type]


def make_horse(store: Store, name: str = "Amber", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "name": name,
        "breed": "Arabian",
        "sex": "mare",
        "birth_date": "2020-05-01",
        "colour": "bay",
        "height_cm": 152,
        "status": "resident",
    }
    args.update(over)
    return add_horse(store, **args)  # type: ignore[arg-type]


def lesson_setup(store: Store) -> dict[str, str]:
    """Owner, horse, instructor, and a 60-min type capped at 2 riders."""
    owner = make_owner(store)
    horse = make_horse(store)
    instructor = lesson.add_instructor(
        store, actor="jo", name="Pat Lane", qualifications="BHS Stage 3", hourly_cents=4500
    )
    lesson.set_lesson_type(
        store,
        actor="jo",
        code="PRIVATE",
        name="Private lesson",
        duration_min=60,
        price_cents=6000,
        max_riders=2,
        tax_bp=1000,
    )
    return {
        "owner": str(owner["ref"]),
        "horse": str(horse["ref"]),
        "instructor": str(instructor["ref"]),
        "type": "PRIVATE",
    }


def rota_setup(store: Store) -> dict[str, str]:
    """Two staff and three shifts: EARLY 06-14, LATE 14-22, NIGHT 22-06."""
    jo = rota.add_staff(
        store,
        actor="mgr",
        name="Jo Hart",
        role="groom",
        hourly_cents=1800,
        max_hours_week_x100=3750,
    )
    ana = rota.add_staff(
        store,
        actor="mgr",
        name="Ana Ruiz",
        role="manager",
        hourly_cents=3000,
        max_hours_week_x100=4000,
    )
    for code, name, starts, ends, overnight in (
        ("EARLY", "Early yard", "06:00", "14:00", False),
        ("LATE", "Late yard", "14:00", "22:00", False),
        ("NIGHT", "Night check", "22:00", "06:00", True),
    ):
        rota.define_shift(
            store,
            actor="mgr",
            code=code,
            name=name,
            starts_time=starts,
            ends_time=ends,
            break_min=30,
            overnight=overnight,
        )
    return {"jo": str(jo["ref"]), "ana": str(ana["ref"])}


def rota_assign(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    """Assign Jo to EARLY on Monday 2026-01-05 unless overridden."""
    args: dict[str, object] = {
        "actor": "mgr",
        "staff_ref": refs["jo"],
        "shift_code": "EARLY",
        "date": "2026-01-05",
    }
    args.update(over)
    return rota.assign_staff(store, **args)  # type: ignore[arg-type]


def arena_setup(store: Store) -> dict[str, str]:
    """Owner plus a 4-horse indoor arena with rates for every purpose."""
    owner = make_owner(store)
    yard_arena = arena.add_arena(
        store,
        actor="jo",
        name="Indoor School",
        surface="sand",
        indoor=True,
        capacity_horses=4,
    )
    rates = {
        "lesson": (3000, 1000),
        "schooling": (2000, 1000),
        "clinic": (5000, 500),
        "event": (8000, 0),
    }
    for purpose, (hourly, tax_bp) in rates.items():
        arena.set_arena_rate(
            store,
            actor="jo",
            arena_ref=str(yard_arena["ref"]),
            purpose=purpose,
            hourly_cents=hourly,
            tax_bp=tax_bp,
        )
    return {"owner": str(owner["ref"]), "arena": str(yard_arena["ref"])}


def seed_refs(store: Store, *, horses: tuple[int, ...] = (), owners: tuple[int, ...] = ()) -> None:
    """Insert bare horse/owner rows with fixed ids for FK references.

    Yard/feed tests address horses by raw id; since the integrity
    block (migrations 85-89) those ids must exist. Rows are minimal
    and inserted directly, bypassing audit, as test fixtures only.
    """
    stamp = "2026-01-01T00:00:00Z"
    with store.transaction() as conn:
        for horse_id in horses:
            conn.execute(
                "INSERT OR IGNORE INTO horses (id, ref, name, breed, sex,"
                " birth_date, colour, height_cm, status, created_at,"
                " created_by, updated_at, updated_by) VALUES (?, ?, ?,"
                " 'Arabian', 'mare', '2020-05-01', 'bay', 152, 'resident',"
                " ?, 'seed', ?, 'seed')",
                (horse_id, f"HRS-SEED{horse_id}", f"Seed {horse_id}", stamp, stamp),
            )
        for owner_id in owners:
            conn.execute(
                "INSERT OR IGNORE INTO owners (id, ref, kind, display_name,"
                " status, created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, 'person', ?, 'active', ?, 'seed', ?, 'seed')",
                (owner_id, f"OWN-SEED{owner_id}", f"Seed {owner_id}", stamp, stamp),
            )


def seed_db_refs(db: str, *, horses: tuple[int, ...] = (), owners: tuple[int, ...] = ()) -> None:
    """seed_refs against a CLI database path (already migrated)."""
    with Store(Path(db)) as store:
        seed_refs(store, horses=horses, owners=owners)


@pytest.fixture()
def yard_store(tmp_path: Path) -> Store:
    """An open store with foundation migrations applied."""
    store = Store(tmp_path / "yard.db").open()
    apply_migrations(store)
    yield store
    store.close()


def run_cli(capsys: pytest.CaptureFixture[str], db: str, *argv: str) -> dict:
    assert main(["--db", db, "--json", *argv]) == 0
    return json.loads(capsys.readouterr().out)


def cli_owner(capsys: pytest.CaptureFixture[str], db: str, name: str) -> dict:
    """Create one active person owner through the CLI."""
    argv = ["owner", "add", "--actor", "jo", "--kind", "person"]
    return run_cli(capsys, db, *argv, "--display-name", name, "--status", "active")


def cli_horse(capsys: pytest.CaptureFixture[str], db: str, *, actor: str = "jo") -> dict:
    """Create Amber the resident Arabian mare through the CLI."""
    argv = ["horse", "add", "--actor", actor, "--name", "Amber", "--breed", "Arabian"]
    argv += ["--sex", "mare", "--birth-date", "2020-05-01", "--colour", "bay"]
    return run_cli(capsys, db, *argv, "--height-cm", "152", "--status", "resident")


def lesson_cli_seeded(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> tuple[str, dict]:
    """CLI-seeded yard: owner, horse, instructor, PRIVATE type refs."""
    db = str(tmp_path / "yard.db")
    run_cli(capsys, db, "init", "--actor", "jo")
    owner = run_cli(
        capsys,
        db,
        *["owner", "add", "--actor", "jo", "--kind", "person"],
        "--display-name",
        "Sam Reed",
        "--status",
        "active",
    )
    horse_argv = [
        "horse",
        "add",
        "--status",
        "resident",
        "--height-cm",
        "152",
        "--colour",
        "bay",
        "--birth-date",
        "2020-05-01",
        "--sex",
        "mare",
        "--breed",
        "Arabian",
        "--name",
        "Amber",
        "--actor",
        "jo",
    ]
    horse = run_cli(capsys, db, *horse_argv)
    instructor = run_cli(
        capsys,
        db,
        *["instructor", "add", "--actor", "jo"],
        "--name",
        "Pat Lane",
        "--qualifications",
        "BHS Stage 3",
        "--hourly-cents",
        "4500",
    )
    run_cli(
        capsys,
        db,
        *["lesson", "type", "set", "--actor", "jo", "--code", "PRIVATE"],
        "--name",
        "Private lesson",
        "--duration-min",
        "60",
        "--price-cents",
        "6000",
        "--max-riders",
        "2",
        "--tax-bp",
        "1000",
    )
    refs = {"owner": owner["ref"], "horse": horse["ref"], "instructor": instructor["ref"]}
    return db, refs


def book_cli(
    capsys: pytest.CaptureFixture[str],
    db: str,
    refs: dict,
    *,
    starts_at: str = "2027-01-10T10:00:00Z",
    rider: str | None = None,
    package: str | None = None,
) -> dict:
    argv = ["lesson", "book", "--actor", "jo", "--type", "PRIVATE"]
    argv += ["--instructor", refs["instructor"], "--starts-at", starts_at]
    argv += ["--rider", rider or f"{refs['owner']}:Sam Reed"]
    if package is not None:
        argv += ["--package", package]
    return run_cli(capsys, db, *argv)
