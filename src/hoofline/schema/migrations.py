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
    # Horses block 15-19. owner_id (migration 16) is a plain integer:
    # the owners block (10-14) is built in parallel and is not on main
    # yet, so no foreign key can reference owners(id) from here. The
    # merge that lands both blocks must add that constraint in a later
    # migration; until then the service validates owner ids as positive
    # integers and never invents an owner row.
    Migration(
        15,
        "horses",
        _table(
            "horses",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "breed TEXT NOT NULL, "
            "sex TEXT NOT NULL CHECK (sex IN ('mare', 'gelding', 'stallion')), "
            "birth_date TEXT NOT NULL, colour TEXT NOT NULL, "
            "height_cm INTEGER NOT NULL CHECK (height_cm BETWEEN 80 AND 220), "
            "status TEXT NOT NULL CHECK (status IN "
            "('expected', 'resident', 'away', 'retired', 'deceased')), "
            "deceased_on TEXT, deceased_note TEXT, " + _META,
            "CREATE INDEX idx_horses_status ON horses (status, name)",
            "CREATE INDEX idx_horses_name ON horses (name, id)",
        ),
    ),
    Migration(
        16,
        "horse_owners",
        _table(
            "horse_owners",
            "horse_id INTEGER NOT NULL REFERENCES horses(id), "
            "owner_id INTEGER NOT NULL CHECK (owner_id > 0), "
            "share_bp INTEGER NOT NULL CHECK (share_bp BETWEEN 1 AND 10000), "
            "is_primary INTEGER NOT NULL CHECK (is_primary IN (0, 1)), " + _META + ", "
            "PRIMARY KEY (horse_id, owner_id)",
            "CREATE UNIQUE INDEX idx_horse_owners_primary ON horse_owners (horse_id) "
            "WHERE is_primary = 1",
            "CREATE INDEX idx_horse_owners_owner ON horse_owners (owner_id, horse_id)",
        ),
    ),
    Migration(
        17,
        "passports",
        _table(
            "passports",
            "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL UNIQUE REFERENCES horses(id), "
            "number TEXT NOT NULL, issuer TEXT NOT NULL, issued_on TEXT NOT NULL, "
            "expires_on TEXT NOT NULL, "
            "microchip TEXT NOT NULL UNIQUE CHECK (length(microchip) = 15), " + _META + ", "
            "UNIQUE (issuer, number), CHECK (expires_on >= issued_on)",
            "CREATE INDEX idx_passports_expiry ON passports (expires_on, horse_id)",
        ),
    ),
    Migration(
        18,
        "horse_measurements",
        _table(
            "horse_measurements",
            "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL REFERENCES horses(id), "
            "measured_on TEXT NOT NULL, "
            "weight_kg_x10 INTEGER NOT NULL CHECK (weight_kg_x10 BETWEEN 500 AND 20000), "
            "condition_score INTEGER NOT NULL CHECK (condition_score BETWEEN 1 AND 9), " + _META,
            "CREATE INDEX idx_measurements_horse ON horse_measurements "
            "(horse_id, measured_on DESC, id DESC)",
        ),
    ),
    Migration(
        19,
        "horse_notes_flags",
        (
            *_table(
                "horse_notes",
                "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL REFERENCES horses(id), "
                "body TEXT NOT NULL, pinned INTEGER NOT NULL CHECK (pinned IN (0, 1)), " + _META,
                "CREATE INDEX idx_horse_notes ON horse_notes (horse_id, pinned DESC, id DESC)",
            ),
            *_table(
                "horse_flags",
                "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL REFERENCES horses(id), "
                "kind TEXT NOT NULL CHECK (kind IN "
                "('isolation', 'medical', 'behaviour', 'feeding', 'other')), "
                "detail TEXT NOT NULL, is_active INTEGER NOT NULL CHECK (is_active IN (0, 1)), "
                "cleared_at TEXT, cleared_by TEXT, " + _META,
                "CREATE INDEX idx_horse_flags ON horse_flags (horse_id, is_active, kind)",
            ),
        ),
    ),
)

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
