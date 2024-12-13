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


_META = (
    "created_at TEXT NOT NULL, created_by TEXT NOT NULL, "
    "updated_at TEXT NOT NULL, updated_by TEXT NOT NULL"
)
_ROLES = "'owner', 'manager', 'staff', 'instructor', 'viewer'"


def _table(name: str, columns: str, *indexes: str) -> tuple[str, ...]:
    return (f"CREATE TABLE {name} ({columns})", *indexes)
