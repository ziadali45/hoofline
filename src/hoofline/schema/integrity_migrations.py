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
    Migration(
        86,
        "fk_box_assignments_horse",
        _rebuild(
            "box_assignments",
            (
                "id",
                "box_id",
                "horse_id",
                "from_date",
                "to_date",
                "horse_isolation",
                "status",
                *_META_COLS,
            ),
            "id INTEGER PRIMARY KEY, "
            "box_id INTEGER NOT NULL REFERENCES boxes (id), "
            "horse_id INTEGER NOT NULL REFERENCES horses (id), "
            "from_date TEXT NOT NULL, to_date TEXT, "
            "horse_isolation INTEGER NOT NULL DEFAULT 0 "
            "CHECK (horse_isolation IN (0, 1)), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'ended')), " + _META + ", "
            "CHECK (to_date IS NULL OR to_date > from_date)",
            "CREATE INDEX idx_assign_box ON box_assignments (box_id, from_date, to_date)",
            "CREATE INDEX idx_assign_horse ON box_assignments (horse_id, from_date, to_date)",
        ),
        guard=_orphans(("box_assignments", "horse_id", "horses")),
        rebuild=True,
    ),
    Migration(
        87,
        "fk_turnout_horses",
        (
            *_rebuild(
                "turnout_group_members",
                ("group_id", "horse_id", "added_at", "added_by"),
                "group_id INTEGER NOT NULL REFERENCES turnout_groups (id), "
                "horse_id INTEGER NOT NULL REFERENCES horses (id), "
                "added_at TEXT NOT NULL, added_by TEXT NOT NULL, "
                "PRIMARY KEY (group_id, horse_id)",
                "CREATE INDEX idx_members_horse ON turnout_group_members (horse_id, group_id)",
            ),
            *_rebuild(
                "turnout_session_horses",
                ("session_id", "horse_id"),
                "session_id INTEGER NOT NULL REFERENCES turnout_sessions (id), "
                "horse_id INTEGER NOT NULL REFERENCES horses (id), "
                "PRIMARY KEY (session_id, horse_id)",
                "CREATE INDEX idx_session_horses ON turnout_session_horses (horse_id, session_id)",
            ),
        ),
        guard=_orphans(
            ("turnout_group_members", "horse_id", "horses"),
            ("turnout_session_horses", "horse_id", "horses"),
        ),
        rebuild=True,
    ),
)
