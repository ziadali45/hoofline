"""Migration value type and DDL helpers shared by migration blocks."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from hoofline.errors import StorageError


@dataclass(frozen=True)
class Migration:
    """One immutable, numbered schema step.

    ``guard`` is an optional SELECT returning one orphan-row count;
    a nonzero count refuses the migration loudly before any DDL
    runs. ``rebuild`` marks table-rebuild migrations (the SQLite
    way to add a foreign key): the runner disables FK enforcement
    around the transaction and verifies ``foreign_key_check``
    inside it, so a bad rebuild rolls back whole. Neither field
    feeds the checksum, which covers the statements alone.
    """

    version: int
    name: str
    statements: tuple[str, ...]
    guard: str | None = None
    rebuild: bool = False

    def __post_init__(self) -> None:
        if self.version < 1:
            raise StorageError("migration version must be positive", detail=str(self.version))
        if not self.name.strip() or not self.statements:
            raise StorageError("migration needs a name and statements", detail=self.name)

    @property
    def checksum(self) -> str:
        joined = "\n".join(statement.strip() for statement in self.statements)
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()


META = (
    "created_at TEXT NOT NULL, created_by TEXT NOT NULL, "
    "updated_at TEXT NOT NULL, updated_by TEXT NOT NULL"
)
_META = META
_ROLES = "'owner', 'manager', 'staff', 'instructor', 'viewer'"


def table_ddl(name: str, columns: str, *indexes: str) -> tuple[str, ...]:
    """CREATE TABLE plus its indexes, as one migration's statements."""
    return (f"CREATE TABLE {name} ({columns})", *indexes)


_table = table_ddl
table = table_ddl


def enum_check(column: str, values: tuple[str, ...]) -> str:
    """``CHECK (column IN (...))`` for an enum column, written once."""
    listed = ", ".join(f"'{value}'" for value in values)
    return f"CHECK ({column} IN ({listed}))"


def fk(column: str, table_name: str) -> str:
    """A non-null foreign-key column definition, written once."""
    return f"{column} INTEGER NOT NULL REFERENCES {table_name} (id), "


def index(
    name: str, table_name: str, columns: str, *, unique: bool = False, where: str = ""
) -> str:
    """One CREATE INDEX statement; ``where`` adds a partial predicate."""
    kind = "UNIQUE INDEX" if unique else "INDEX"
    tail = f" WHERE {where}" if where else ""
    return f"CREATE {kind} {name} ON {table_name} ({columns}){tail}"


# DDL fragments shared by a table's creating migration and its
# integrity-block rebuild (85-89), which differ only in the
# reference column between head and tail. Sharing the fragments
# keeps the two definitions from drifting; the composed statement
# strings — and therefore the checksums — are unchanged.
LESSONS_DDL_HEAD = (
    "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
    "type_id INTEGER NOT NULL REFERENCES lesson_types (id), "
    "instructor_id INTEGER NOT NULL REFERENCES instructors (id), "
    "horse_id INTEGER REFERENCES horses (id), "
)
LESSONS_DDL_TAIL = (
    "starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, "
    "duration_min INTEGER NOT NULL CHECK (duration_min BETWEEN 5 AND 480), "
    "status TEXT NOT NULL DEFAULT 'booked' "
    "CHECK (status IN ('booked', 'completed', 'cancelled', 'no_show')), "
    "price_cents INTEGER NOT NULL CHECK (price_cents >= 0), "
    "tax_bp INTEGER NOT NULL CHECK (tax_bp BETWEEN 0 AND 10000), "
    "tax_cents INTEGER NOT NULL CHECK (tax_cents >= 0), "
    "instructor_hourly_cents INTEGER NOT NULL "
    "CHECK (instructor_hourly_cents >= 0), "
    "credit_state TEXT NOT NULL DEFAULT 'none' CHECK (credit_state IN "
    "('none', 'reserved', 'consumed', 'refunded', 'forfeited')), "
    "notes TEXT, cancel_reason TEXT, " + _META + ", "
    "CHECK (ends_at > starts_at), "
    "CHECK ((package_id IS NULL) = (credit_state = 'none'))"
)
STOCK_MOVEMENTS_DDL_HEAD = (
    "id INTEGER PRIMARY KEY, "
    "item_id INTEGER NOT NULL REFERENCES stock_items (id), "
    "kind TEXT NOT NULL "
    "CHECK (kind IN ('receipt', 'issue', 'waste', 'adjustment')), "
    "qty_x100 INTEGER NOT NULL CHECK (qty_x100 != 0), "
    "unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0), "
    "at TEXT NOT NULL, actor TEXT NOT NULL, note TEXT, "
)
STOCK_MOVEMENTS_INDEXES = (
    "CREATE INDEX idx_stock_movements_item ON stock_movements (item_id, id)",
    "CREATE INDEX idx_stock_movements_at ON stock_movements (at, kind)",
    "CREATE UNIQUE INDEX idx_stock_movements_daily_issue "
    "ON stock_movements (plan_id, issue_date, item_id) "
    "WHERE kind = 'issue' AND plan_id IS NOT NULL AND issue_date IS NOT NULL",
)
