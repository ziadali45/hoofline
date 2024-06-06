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
        35,
        "stock_items",
        _table(
            "stock_items",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "kind TEXT NOT NULL CHECK (kind IN ('feed', 'hay', 'bedding', 'supplement')), "
            "unit TEXT NOT NULL CHECK (unit IN ('kg', 'bale', 'bag', 'scoop')), "
            "reorder_level_x100 INTEGER NOT NULL CHECK (reorder_level_x100 >= 0), "
            "avg_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (avg_cost_cents >= 0), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'discontinued')), " + _META,
            "CREATE UNIQUE INDEX idx_stock_items_name_kind ON stock_items (name, kind)",
            "CREATE INDEX idx_stock_items_status ON stock_items (status, kind, name)",
        ),
    ),
    Migration(
        36,
        "stock_movements",
        _table(
            "stock_movements",
            "id INTEGER PRIMARY KEY, "
            "item_id INTEGER NOT NULL REFERENCES stock_items (id), "
            "kind TEXT NOT NULL "
            "CHECK (kind IN ('receipt', 'issue', 'waste', 'adjustment')), "
            "qty_x100 INTEGER NOT NULL CHECK (qty_x100 != 0), "
            "unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0), "
            "at TEXT NOT NULL, actor TEXT NOT NULL, note TEXT, "
            "horse_id INTEGER CHECK (horse_id IS NULL OR horse_id > 0), "
            "plan_id INTEGER CHECK (plan_id IS NULL OR plan_id > 0), "
            "issue_date TEXT",
            "CREATE INDEX idx_stock_movements_item ON stock_movements (item_id, id)",
            "CREATE INDEX idx_stock_movements_at ON stock_movements (at, kind)",
            "CREATE UNIQUE INDEX idx_stock_movements_daily_issue "
            "ON stock_movements (plan_id, issue_date, item_id) "
            "WHERE kind = 'issue' AND plan_id IS NOT NULL AND issue_date IS NOT NULL",
        ),
    ),
    Migration(
        37,
        "feed_plans",
        _table(
            "feed_plans",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
            "effective_from TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft' "
            "CHECK (status IN ('draft', 'active', 'superseded')), " + _META,
            "CREATE UNIQUE INDEX idx_feed_plans_one_active "
            "ON feed_plans (horse_id) WHERE status = 'active'",
            "CREATE INDEX idx_feed_plans_horse ON feed_plans (horse_id, status, effective_from)",
        ),
    ),
    Migration(
        38,
        "feed_plan_items",
        _table(
            "feed_plan_items",
            "plan_id INTEGER NOT NULL REFERENCES feed_plans (id), "
            "item_id INTEGER NOT NULL REFERENCES stock_items (id), "
            "qty_per_day_x100 INTEGER NOT NULL CHECK (qty_per_day_x100 > 0), "
            "meals_per_day INTEGER NOT NULL CHECK (meals_per_day BETWEEN 1 AND 12), "
            "PRIMARY KEY (plan_id, item_id)",
            "CREATE INDEX idx_feed_plan_items_item ON feed_plan_items (item_id, plan_id)",
        ),
    ),
    Migration(
        39,
        "stock_counts",
        _table(
            "stock_counts",
            "id INTEGER PRIMARY KEY, "
            "item_id INTEGER NOT NULL REFERENCES stock_items (id), "
            "counted_qty_x100 INTEGER NOT NULL CHECK (counted_qty_x100 >= 0), "
            "expected_qty_x100 INTEGER NOT NULL CHECK (expected_qty_x100 >= 0), "
            "variance_x100 INTEGER NOT NULL, at TEXT NOT NULL, "
            "actor TEXT NOT NULL, note TEXT",
            "CREATE INDEX idx_stock_counts_item ON stock_counts (item_id, id)",
            "CREATE INDEX idx_stock_counts_at ON stock_counts (at, actor)",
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
