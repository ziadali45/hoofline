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
    Migration(
        88,
        "fk_feed_horses",
        (
            *_rebuild(
                "feed_plans",
                ("id", "ref", "horse_id", "effective_from", "status", *_META_COLS),
                "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
                "horse_id INTEGER NOT NULL REFERENCES horses (id), "
                "effective_from TEXT NOT NULL, "
                "status TEXT NOT NULL DEFAULT 'draft' "
                "CHECK (status IN ('draft', 'active', 'superseded')), " + _META,
                "CREATE UNIQUE INDEX idx_feed_plans_one_active "
                "ON feed_plans (horse_id) WHERE status = 'active'",
                "CREATE INDEX idx_feed_plans_horse "
                "ON feed_plans (horse_id, status, effective_from)",
            ),
            *_rebuild(
                "stock_movements",
                (
                    "id",
                    "item_id",
                    "kind",
                    "qty_x100",
                    "unit_cost_cents",
                    "at",
                    "actor",
                    "note",
                    "horse_id",
                    "plan_id",
                    "issue_date",
                ),
                "id INTEGER PRIMARY KEY, "
                "item_id INTEGER NOT NULL REFERENCES stock_items (id), "
                "kind TEXT NOT NULL "
                "CHECK (kind IN ('receipt', 'issue', 'waste', 'adjustment')), "
                "qty_x100 INTEGER NOT NULL CHECK (qty_x100 != 0), "
                "unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0), "
                "at TEXT NOT NULL, actor TEXT NOT NULL, note TEXT, "
                "horse_id INTEGER REFERENCES horses (id), "
                "plan_id INTEGER REFERENCES feed_plans (id), "
                "issue_date TEXT",
                "CREATE INDEX idx_stock_movements_item ON stock_movements (item_id, id)",
                "CREATE INDEX idx_stock_movements_at ON stock_movements (at, kind)",
                "CREATE UNIQUE INDEX idx_stock_movements_daily_issue "
                "ON stock_movements (plan_id, issue_date, item_id) "
                "WHERE kind = 'issue' AND plan_id IS NOT NULL AND issue_date IS NOT NULL",
            ),
        ),
        guard=_orphans(
            ("feed_plans", "horse_id", "horses"),
            ("stock_movements", "horse_id", "horses"),
            ("stock_movements", "plan_id", "feed_plans"),
        ),
        rebuild=True,
    ),
    Migration(
        89,
        "fk_lessons_package",
        _rebuild(
            "lessons",
            (
                "id",
                "ref",
                "type_id",
                "instructor_id",
                "horse_id",
                "package_id",
                "starts_at",
                "ends_at",
                "duration_min",
                "status",
                "price_cents",
                "tax_bp",
                "tax_cents",
                "instructor_hourly_cents",
                "credit_state",
                "notes",
                "cancel_reason",
                *_META_COLS,
            ),
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "type_id INTEGER NOT NULL REFERENCES lesson_types (id), "
            "instructor_id INTEGER NOT NULL REFERENCES instructors (id), "
            "horse_id INTEGER REFERENCES horses (id), "
            "package_id INTEGER REFERENCES lesson_packages (id), "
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
            "CHECK ((package_id IS NULL) = (credit_state = 'none'))",
            "CREATE INDEX idx_lessons_instructor ON lessons (instructor_id, starts_at, ends_at)",
            "CREATE INDEX idx_lessons_horse ON lessons (horse_id, starts_at, ends_at)",
            "CREATE INDEX idx_lessons_status ON lessons (status, starts_at)",
            "CREATE INDEX idx_lessons_package ON lessons (package_id, status)",
        ),
        guard=_orphans(("lessons", "package_id", "lesson_packages")),
        rebuild=True,
    ),
)
