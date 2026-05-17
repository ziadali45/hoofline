"""Portability schema 100-104: tables, checks, upgrade path."""

from pathlib import Path

import pytest

from hoofline.errors import StorageError
from hoofline.schema import MIGRATIONS, apply_migrations, current_version, migrations
from hoofline.store import Store

META = ("2027-01-01T00:00:00Z", "jo", "2027-01-01T00:00:00Z", "jo")


def test_block_versions_and_tables(yard_store: Store) -> None:
    versions = [migration.version for migration in MIGRATIONS]
    assert [v for v in versions if 100 <= v <= 104] == [100, 101, 102, 103, 104]
    assert current_version(yard_store) == versions[-1] == 124
    tables = {
        row["name"]
        for row in yard_store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {
        "export_bundles",
        "export_bundle_sections",
        "import_runs",
        "backup_records",
        "search_index_entries",
    } <= tables


def test_import_counts_check(yard_store: Store) -> None:
    with (
        pytest.raises(StorageError, match="integrity constraint failed"),
        yard_store.transaction() as conn,
    ):
        conn.execute(
            "INSERT INTO import_runs (ref, source, status, file_name, checksum,"
            " rows_total, rows_created, rows_skipped, rows_failed,"
            " created_at, created_by, updated_at, updated_by) VALUES"
            " ('IMP-AAAAAA', 'bundle', 'applied', 'x.json', ?, 5, 1, 1, 1,"
            " ?, ?, ?, ?)",
            ("a" * 64, *META),
        )


def test_search_entry_unique_per_entity(yard_store: Store) -> None:
    insert = (
        "INSERT INTO search_index_entries (entity_type, entity_ref, title,"
        " body, created_at, created_by, updated_at, updated_by)"
        " VALUES ('owner', 'OWN-AAAAAA', 'A', 'a', ?, ?, ?, ?)"
    )
    with yard_store.transaction() as conn:
        conn.execute(insert, META)
    with (
        pytest.raises(StorageError, match="integrity constraint failed"),
        yard_store.transaction() as conn,
    ):
        conn.execute(insert, META)


def test_upgrade_from_99(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = Store(tmp_path / "yard.db").open()
    legacy = tuple(m for m in migrations.MIGRATIONS if m.version < 100)
    monkeypatch.setattr(migrations, "MIGRATIONS", legacy)
    apply_migrations(store)
    monkeypatch.undo()
    assert current_version(store) == 99
    assert apply_migrations(store) == [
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
    assert apply_migrations(store) == [] and current_version(store) == 124
    store.close()
