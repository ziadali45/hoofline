"""Tack & equipment migrations 70-74 (group 13).

Items carry a ``TAC-`` reference, an optional owner (null means
yard-owned), a condition, and a lifecycle status; condition
``repair`` and status ``repair`` move together in the service
layer. Money is integer USD cents (``purchase_cents``, maintenance
``cost_cents``) and dates are yard-local ``YYYY-MM-DD`` while
loan/check timestamps are UTC ISO with ``Z``. One active
assignment and one active loan per item are partial unique
indexes, so the database itself refuses double use even if a
service check is ever bypassed. See ``docs/tack.md``.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

TACK_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        70,
        "tack_items",
        _table(
            "tack_items",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL "
            "CHECK (kind IN ('saddle', 'bridle', 'rug', 'boots', 'other')), "
            "name TEXT NOT NULL, size TEXT, "
            "owner_id INTEGER REFERENCES owners (id), "
            "condition TEXT NOT NULL "
            "CHECK (condition IN ('new', 'good', 'worn', 'repair')), "
            "status TEXT NOT NULL DEFAULT 'stored' "
            "CHECK (status IN ('in_use', 'stored', 'repair', 'retired', 'lost')), "
            "purchase_cents INTEGER NOT NULL CHECK (purchase_cents >= 0), "
            "purchased_on TEXT NOT NULL, status_note TEXT, " + _META + ", "
            "CHECK ((condition = 'repair') = (status = 'repair')), "
            "CHECK (status != 'lost' OR status_note IS NOT NULL)",
            "CREATE INDEX idx_tack_items_status ON tack_items (status, kind, name)",
            "CREATE INDEX idx_tack_items_owner ON tack_items (owner_id, status)",
            "CREATE INDEX idx_tack_items_condition ON tack_items (condition, kind)",
        ),
    ),
    Migration(
        71,
        "tack_assignments",
        _table(
            "tack_assignments",
            "id INTEGER PRIMARY KEY, "
            "item_id INTEGER NOT NULL REFERENCES tack_items (id), "
            "horse_id INTEGER NOT NULL REFERENCES horses (id), "
            "from_date TEXT NOT NULL, to_date TEXT, " + _META + ", "
            "CHECK (to_date IS NULL OR to_date >= from_date)",
            "CREATE UNIQUE INDEX idx_tack_assign_active ON tack_assignments (item_id) "
            "WHERE to_date IS NULL",
            "CREATE INDEX idx_tack_assign_horse ON tack_assignments (horse_id, from_date)",
            "CREATE INDEX idx_tack_assign_item ON tack_assignments (item_id, from_date)",
        ),
    ),
    Migration(
        72,
        "tack_maintenance",
        _table(
            "tack_maintenance",
            "id INTEGER PRIMARY KEY, "
            "item_id INTEGER NOT NULL REFERENCES tack_items (id), "
            "at TEXT NOT NULL, "
            "kind TEXT NOT NULL CHECK (kind IN ('clean', 'repair', 'fit_check')), "
            "cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0), "
            "next_due_on TEXT, note TEXT, " + _META + ", "
            "CHECK ((kind = 'fit_check') = (next_due_on IS NOT NULL))",
            "CREATE INDEX idx_tack_maint_item ON tack_maintenance (item_id, at)",
            "CREATE INDEX idx_tack_maint_due ON tack_maintenance (next_due_on, kind)",
        ),
    ),
    Migration(
        73,
        "tack_checks",
        _table(
            "tack_checks",
            "id INTEGER PRIMARY KEY, "
            "item_id INTEGER NOT NULL REFERENCES tack_items (id), "
            "at TEXT NOT NULL, actor TEXT NOT NULL, "
            "result TEXT NOT NULL CHECK (result IN ('pass', 'fail')), "
            "notes TEXT, " + _META,
            "CREATE INDEX idx_tack_checks_item ON tack_checks (item_id, at)",
            "CREATE INDEX idx_tack_checks_result ON tack_checks (result, at)",
        ),
    ),
    Migration(
        74,
        "tack_loans",
        _table(
            "tack_loans",
            "id INTEGER PRIMARY KEY, "
            "item_id INTEGER NOT NULL REFERENCES tack_items (id), "
            "borrower TEXT NOT NULL, out_at TEXT NOT NULL, "
            "due_on TEXT NOT NULL, returned_at TEXT, " + _META + ", "
            "CHECK (returned_at IS NULL OR returned_at >= out_at)",
            "CREATE UNIQUE INDEX idx_tack_loans_active ON tack_loans (item_id) "
            "WHERE returned_at IS NULL",
            "CREATE INDEX idx_tack_loans_due ON tack_loans (due_on, returned_at)",
            "CREATE INDEX idx_tack_loans_borrower ON tack_loans (borrower, out_at)",
        ),
    ),
)
