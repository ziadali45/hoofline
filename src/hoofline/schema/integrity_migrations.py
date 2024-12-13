"""Integrity block 85-89: foreign keys for plain-integer references.

Domain blocks were built in parallel, so cross-block references
(``horse_owners.owner_id``, yard/feed ``horse_id``, lesson
``package_id``) shipped as plain integers validated only as
positive. This block sits at 85-89, clear of the domain blocks
(50-54 stays reserved for arena), and adds the missing foreign
keys. SQLite cannot add an FK in place, so each migration rebuilds
its table(s) preserving every row; the guard refuses loudly when
orphan rows would violate the new key, leaving the database
untouched for the operator to fix references first.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration


def _rebuild(
    table: str, columns: tuple[str, ...], definition: str, *indexes: str
) -> tuple[str, ...]:
    """Statements copying ``table`` into an identical table with FKs."""
    cols = ", ".join(columns)
    return (
        f"CREATE TABLE new_{table} ({definition})",
        f"INSERT INTO new_{table} ({cols}) SELECT {cols} FROM {table}",
        f"DROP TABLE {table}",
        f"ALTER TABLE new_{table} RENAME TO {table}",
        *indexes,
    )


def _orphans(*checks: tuple[str, str, str]) -> str:
    """Guard SELECT counting rows whose reference has no parent row."""
    parts = [
        f"(SELECT COUNT(*) FROM {table} WHERE {column} IS NOT NULL"
        f" AND {column} NOT IN (SELECT id FROM {parent}))"
        for table, column, parent in checks
    ]
    return "SELECT " + " + ".join(parts)


_META_COLS = ("created_at", "created_by", "updated_at", "updated_by")

INTEGRITY_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        85,
        "fk_horse_owners_owner",
        _rebuild(
            "horse_owners",
            ("horse_id", "owner_id", "share_bp", "is_primary", *_META_COLS),
            "horse_id INTEGER NOT NULL REFERENCES horses(id), "
            "owner_id INTEGER NOT NULL REFERENCES owners(id), "
            "share_bp INTEGER NOT NULL CHECK (share_bp BETWEEN 1 AND 10000), "
            "is_primary INTEGER NOT NULL CHECK (is_primary IN (0, 1)), " + _META + ", "
            "PRIMARY KEY (horse_id, owner_id)",
            "CREATE UNIQUE INDEX idx_horse_owners_primary ON horse_owners (horse_id) "
            "WHERE is_primary = 1",
            "CREATE INDEX idx_horse_owners_owner ON horse_owners (owner_id, horse_id)",
        ),
        guard=_orphans(("horse_owners", "owner_id", "owners")),
        rebuild=True,
    ),
)
