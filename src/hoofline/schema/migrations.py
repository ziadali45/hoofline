"""Migration registry and runner (see package docstring for blocks)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from hoofline.errors import StorageError
from hoofline.records import utc_now_iso
from hoofline.store import Store


@dataclass(frozen=True)
class Migration:
    """One immutable, numbered schema step."""

    version: int
    name: str
    statements: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.version < 1:
            raise StorageError("migration version must be positive", detail=str(self.version))
        if not self.name.strip() or not self.statements:
            raise StorageError("migration needs a name and statements", detail=self.name)

    @property
    def checksum(self) -> str:
        joined = "\n".join(statement.strip() for statement in self.statements)
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()


_MIGRATION_0001 = Migration(
    version=1,
    name="users",
    statements=(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN
                ('owner', 'manager', 'staff', 'instructor', 'viewer')),
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL
        )
        """,
        "CREATE INDEX idx_users_role ON users (role, is_active)",
    ),
)


_MIGRATION_0002 = Migration(
    version=2,
    name="audit_log",
    statements=(
        """
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            detail_json TEXT NOT NULL DEFAULT '{}',
            prev_hash TEXT NOT NULL,
            entry_hash TEXT NOT NULL UNIQUE
        )
        """,
        "CREATE INDEX idx_audit_entity ON audit_log (entity_type, entity_id, id)",
        "CREATE INDEX idx_audit_actor ON audit_log (actor, id)",
    ),
)


_MIGRATION_0003 = Migration(
    version=3,
    name="settings",
    statements=(
        """
        CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL
        )
        """,
    ),
)

MIGRATIONS: tuple[Migration, ...] = (_MIGRATION_0001, _MIGRATION_0002, _MIGRATION_0003)

_REGISTRY_DDL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


def _applied(store: Store) -> dict[int, str]:
    store.conn.execute(_REGISTRY_DDL)
    rows = store.query("SELECT version, checksum FROM schema_migrations ORDER BY version")
    return {int(str(row["version"])): str(row["checksum"]) for row in rows}


def current_version(store: Store) -> int:
    """Highest applied migration version, or 0 on a fresh database."""
    applied = _applied(store)
    return max(applied) if applied else 0


def apply_migrations(store: Store) -> list[int]:
    """Apply pending migrations in order; returns versions applied now.

    Already-applied migrations are checksum-verified: editing a
    shipped migration is a storage error, never a silent re-run.
    Each migration commits atomically with its registry row.
    """
    versions = [migration.version for migration in MIGRATIONS]
    if versions != sorted(set(versions)):
        raise StorageError("migration versions must be unique and ascending")
    applied = _applied(store)
    known = {migration.version: migration for migration in MIGRATIONS}
    for version, checksum in applied.items():
        migration = known.get(version)
        if migration is None:
            raise StorageError("database has unknown migration", detail=str(version))
        if migration.checksum != checksum:
            raise StorageError("migration checksum drift", detail=migration.name)
    done: list[int] = []
    for migration in MIGRATIONS:
        if migration.version in applied:
            continue
        with store.transaction() as conn:
            for statement in migration.statements:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, checksum, applied_at)"
                " VALUES (?, ?, ?, ?)",
                (migration.version, migration.name, migration.checksum, utc_now_iso()),
            )
        done.append(migration.version)
    return done
