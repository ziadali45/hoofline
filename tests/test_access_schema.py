"""Schema block 80-84: tables, checks, and registry order."""

from __future__ import annotations

import pytest

from hoofline.schema import MIGRATIONS
from hoofline.store import Store

TABLES = ("permissions", "role_permissions", "report_snapshots", "data_quality_issues")


def test_access_migrations_registered_in_order() -> None:
    versions = [migration.version for migration in MIGRATIONS]
    assert versions == sorted(set(versions))
    assert [v for v in versions if 80 <= v <= 84] == [80, 81, 82, 83, 84]
    assert versions[-1] == 124  # farrier block (120-124) is latest


def test_access_tables_exist(yard_store: Store) -> None:
    names = {
        str(row["name"])
        for row in yard_store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert set(TABLES) | {"audit_exports"} <= names


def test_permission_code_must_match_domain_action(yard_store: Store) -> None:
    stamp = "2026-01-01T00:00:00Z"
    with pytest.raises(Exception, match="integrity"), yard_store.transaction() as conn:
        conn.execute(
            "INSERT INTO permissions (code, domain, action, description,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES ('invoice.issue', 'horse', 'update', 'x', ?, 'jo', ?, 'jo')",
            (stamp, stamp),
        )
