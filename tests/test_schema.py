"""Migrations: order, idempotence, checksum drift, foundation tables."""

from pathlib import Path

import pytest

from hoofline.errors import StorageError
from hoofline.schema import MIGRATIONS, apply_migrations, current_version
from hoofline.store import Store


def test_apply_creates_foundation_tables(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        assert current_version(store) == 0
        assert apply_migrations(store) == [1, 2, 3, 35, 36, 37, 38, 39]
        assert current_version(store) == 39
        tables = {
            r["name"] for r in store.query("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"users", "audit_log", "settings", "schema_migrations"} <= tables
        assert {
            "stock_items",
            "stock_movements",
            "feed_plans",
            "feed_plan_items",
            "stock_counts",
        } <= tables


def test_apply_is_idempotent(yard_store: Store) -> None:
    assert apply_migrations(yard_store) == []
    rows = yard_store.query("SELECT version FROM schema_migrations ORDER BY version")
    assert [row["version"] for row in rows] == [1, 2, 3, 35, 36, 37, 38, 39]


@pytest.mark.parametrize(
    ("sql", "params", "match"),
    [
        ("UPDATE schema_migrations SET checksum=? WHERE version=?", ("0" * 64, 1), "drift"),
        ("INSERT INTO schema_migrations VALUES (?,?,?,?)", (999, "future", "x", "t"), "unknown"),
    ],
)
def test_registry_tampering_rejected(
    yard_store: Store, sql: str, params: tuple[object, ...], match: str
) -> None:
    with yard_store.transaction() as conn:
        conn.execute(sql, params)
    with pytest.raises(StorageError, match=match):
        apply_migrations(yard_store)


def test_registry_versions_ascending_and_unique() -> None:
    versions = [migration.version for migration in MIGRATIONS]
    assert versions == sorted(set(versions))
    assert all(len(migration.checksum) == 64 for migration in MIGRATIONS)
