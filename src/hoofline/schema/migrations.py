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


_META = (
    "created_at TEXT NOT NULL, created_by TEXT NOT NULL, "
    "updated_at TEXT NOT NULL, updated_by TEXT NOT NULL"
)
_ROLES = "'owner', 'manager', 'staff', 'instructor', 'viewer'"


def _table(name: str, columns: str, *indexes: str) -> tuple[str, ...]:
    return (f"CREATE TABLE {name} ({columns})", *indexes)


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        1,
        "users",
        _table(
            "users",
            "id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL, "
            f"role TEXT NOT NULL CHECK (role IN ({_ROLES})), "
            "is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)), " + _META,
            "CREATE INDEX idx_users_role ON users (role, is_active)",
        ),
    ),
    Migration(
        2,
        "audit_log",
        _table(
            "audit_log",
            "id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, "
            "entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, "
            "detail_json TEXT NOT NULL DEFAULT '{}', prev_hash TEXT NOT NULL, "
            "entry_hash TEXT NOT NULL UNIQUE",
            "CREATE INDEX idx_audit_entity ON audit_log (entity_type, entity_id, id)",
            "CREATE INDEX idx_audit_actor ON audit_log (actor, id)",
        ),
    ),
    Migration(
        3,
        "settings",
        _table(
            "settings",
            "key TEXT PRIMARY KEY, value TEXT NOT NULL, "
            "updated_at TEXT NOT NULL, updated_by TEXT NOT NULL",
        ),
    ),
    Migration(
        10,
        "owners",
        _table(
            "owners",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL CHECK (kind IN ('person', 'business')), "
            "display_name TEXT NOT NULL, legal_name TEXT, email TEXT, phone TEXT, "
            "status TEXT NOT NULL CHECK (status IN "
            "('prospect', 'active', 'suspended', 'archived')), " + _META + ", "
            "CHECK ((kind = 'business' AND legal_name IS NOT NULL) OR "
            "(kind = 'person' AND legal_name IS NULL))",
            "CREATE UNIQUE INDEX idx_owners_email ON owners (email) "
            "WHERE email IS NOT NULL",
            "CREATE INDEX idx_owners_status ON owners (status, display_name)",
            "CREATE INDEX idx_owners_kind ON owners (kind, status)",
        ),
    ),
    Migration(
        11,
        "owner_contacts",
        _table(
            "owner_contacts",
            "id INTEGER PRIMARY KEY, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "channel TEXT NOT NULL CHECK (channel IN ('email', 'phone')), "
            "value TEXT NOT NULL, label TEXT, "
            "is_primary INTEGER NOT NULL CHECK (is_primary IN (0, 1)), "
            "verified_at TEXT, " + _META + ", "
            "UNIQUE (owner_id, channel, value)",
            "CREATE UNIQUE INDEX idx_contacts_primary ON owner_contacts "
            "(owner_id, channel) WHERE is_primary = 1",
            "CREATE INDEX idx_contacts_owner ON owner_contacts (owner_id, channel)",
            "CREATE INDEX idx_contacts_value ON owner_contacts (channel, value)",
        ),
    ),
    Migration(
        12,
        "owner_addresses",
        _table(
            "owner_addresses",
            "id INTEGER PRIMARY KEY, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "label TEXT NOT NULL CHECK (label IN ('home', 'billing', 'yard', 'other')), "
            "line1 TEXT NOT NULL, line2 TEXT, city TEXT NOT NULL, region TEXT, "
            "postcode TEXT NOT NULL, country TEXT NOT NULL "
            "CHECK (length(country) = 2), " + _META,
            "CREATE INDEX idx_addresses_owner ON owner_addresses (owner_id, label)",
            "CREATE INDEX idx_addresses_postcode ON owner_addresses (country, postcode)",
        ),
    ),
    Migration(
        13,
        "emergency_contacts",
        _table(
            "emergency_contacts",
            "id INTEGER PRIMARY KEY, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "name TEXT NOT NULL, relation TEXT NOT NULL, phone TEXT NOT NULL, "
            "priority INTEGER NOT NULL CHECK (priority >= 1), " + _META + ", "
            "UNIQUE (owner_id, priority)",
            "CREATE INDEX idx_emergency_owner ON emergency_contacts "
            "(owner_id, priority)",
        ),
    ),
    Migration(
        14,
        "owner_notes",
        _table(
            "owner_notes",
            "id INTEGER PRIMARY KEY, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "body TEXT NOT NULL, "
            "pinned INTEGER NOT NULL CHECK (pinned IN (0, 1)), " + _META,
            "CREATE INDEX idx_notes_owner ON owner_notes "
            "(owner_id, pinned DESC, id DESC)",
        ),
    ),
)

SCHEMA_VERSION = MIGRATIONS[-1].version

_REGISTRY_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, "
    "name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TEXT NOT NULL)"
)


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
