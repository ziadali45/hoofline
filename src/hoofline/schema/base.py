"""Migration value type and DDL helpers shared by migration blocks."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from hoofline.errors import StorageError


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
