"""Integrity block 85-89: upgrade preserves rows, orphans refuse."""

from pathlib import Path

import pytest

from conftest import seed_refs
from hoofline.assignments import assign_box
from hoofline.boxes import add_box
from hoofline.errors import StorageError
from hoofline.schema import apply_migrations, current_version
from hoofline.schema import migrations as registry
from hoofline.store import Store

STAMP = "2026-01-01T00:00:00Z"


def _legacy_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Store:
    """A database migrated to 84 (through access), pre-integrity."""
    store = Store(tmp_path / "yard.db").open()
    legacy = tuple(m for m in registry.MIGRATIONS if m.version < 85)
    monkeypatch.setattr(registry, "MIGRATIONS", legacy)
    apply_migrations(store)
    monkeypatch.undo()
    assert current_version(store) == 84
    return store


def _fk_parents(store: Store, table: str) -> set[str]:
    rows = store.query(f"PRAGMA foreign_key_list({table})")
    return {str(row["table"]) for row in rows}


def test_upgrade_preserves_rows_and_adds_foreign_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _legacy_store(tmp_path, monkeypatch)
    seed_refs(store, horses=(7,), owners=(11,))
    box = add_box(store, actor="sam", barn="North", name="B1", size_m2_x10=144, kind="standard")
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO horse_owners VALUES (7, 11, 10000, 1, ?, 'jo', ?, 'jo')",
            (STAMP, STAMP),
        )
        conn.execute(
            "INSERT INTO box_assignments (box_id, horse_id, from_date, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, 7, '2027-01-01', 'active', ?, 'sam', ?, 'sam')",
            (box["id"], STAMP, STAMP),
        )
    expected = [
        85,
        86,
        87,
        88,
        89,
        90,
        91,
        92,
        93,
        94,
        95,
        96,
        97,
        98,
        99,
        100,
        101,
        102,
        103,
        104,
        105,
        106,
        107,
        108,
        109,
        110,
        111,
        112,
        113,
        114,
        115,
        116,
        117,
        118,
        119,
        120,
        121,
        122,
        123,
        124,
    ]
    assert apply_migrations(store) == expected
    assert current_version(store) == 124
    owners = store.query("SELECT horse_id, owner_id, share_bp FROM horse_owners")
    assert owners == [{"horse_id": 7, "owner_id": 11, "share_bp": 10000}]
    assigned = store.query("SELECT horse_id, from_date FROM box_assignments")
    assert assigned == [{"horse_id": 7, "from_date": "2027-01-01"}]
    assert _fk_parents(store, "horse_owners") == {"horses", "owners"}
    assert _fk_parents(store, "box_assignments") == {"boxes", "horses"}
    assert _fk_parents(store, "turnout_group_members") == {"turnout_groups", "horses"}
    assert _fk_parents(store, "feed_plans") == {"horses"}
    assert _fk_parents(store, "stock_movements") == {"stock_items", "horses", "feed_plans"}
    assert _fk_parents(store, "lessons") == {
        "lesson_types",
        "instructors",
        "horses",
        "lesson_packages",
    }
    assert store.query("PRAGMA foreign_key_check") == []
    store.close()


def test_orphan_rows_refuse_loudly_until_fixed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _legacy_store(tmp_path, monkeypatch)
    seed_refs(store, horses=(7,))
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO horse_owners VALUES (7, 999, 10000, 1, ?, 'jo', ?, 'jo')",
            (STAMP, STAMP),
        )
    with pytest.raises(StorageError, match="orphan rows block migration"):
        apply_migrations(store)
    # Blocks through access 80-84 applied; orphan guard stops at 85.
    assert current_version(store) == 84
    assert _fk_parents(store, "horse_owners") == {"horses"}
    seed_refs(store, owners=(999,))
    assert apply_migrations(store) == [
        85,
        86,
        87,
        88,
        89,
        90,
        91,
        92,
        93,
        94,
        95,
        96,
        97,
        98,
        99,
        100,
        101,
        102,
        103,
        104,
        105,
        106,
        107,
        108,
        109,
        110,
        111,
        112,
        113,
        114,
        115,
        116,
        117,
        118,
        119,
        120,
        121,
        122,
        123,
        124,
    ]
    store.close()


def test_unknown_horse_assignment_is_typed_storage_error(yard_store: Store) -> None:
    box = add_box(
        yard_store, actor="sam", barn="North", name="B1", size_m2_x10=144, kind="standard"
    )
    with pytest.raises(StorageError, match="integrity constraint failed"):
        assign_box(
            yard_store,
            actor="sam",
            box_id=int(str(box["id"])),
            horse_id=4242,
            from_date="2027-01-01",
        )
