"""Migrations: order, idempotence, checksum drift, foundation tables."""

from pathlib import Path

import pytest

from hoofline.errors import StorageError
from hoofline.schema import MIGRATIONS, apply_migrations, current_version
from hoofline.store import Store


def test_apply_creates_foundation_tables(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        assert current_version(store) == 0
        assert apply_migrations(store) == [1, 2, 3]
        assert current_version(store) == 3
        tables = {r["name"] for r in store.query("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"users", "audit_log", "settings", "schema_migrations"} <= tables


def test_apply_is_idempotent(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        assert apply_migrations(store) == [1, 2, 3]
        assert apply_migrations(store) == []
        rows = store.query("SELECT version FROM schema_migrations ORDER BY version")
        assert [row["version"] for row in rows] == [1, 2, 3]


def test_checksum_drift_rejected(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        apply_migrations(store)
        with store.transaction() as conn:
            conn.execute("UPDATE schema_migrations SET checksum=? WHERE version=?", ("0" * 64, 1))
        with pytest.raises(StorageError, match="drift"):
            apply_migrations(store)


def test_unknown_applied_migration_rejected(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        apply_migrations(store)
        with store.transaction() as conn:
            conn.execute("INSERT INTO schema_migrations VALUES (?,?,?,?)", (999, "future", "x", "t"))
        with pytest.raises(StorageError, match="unknown"):
            apply_migrations(store)


def test_registry_versions_ascending_and_unique() -> None:
    versions = [migration.version for migration in MIGRATIONS]
    assert versions == sorted(set(versions))
    assert all(len(migration.checksum) == 64 for migration in MIGRATIONS)
