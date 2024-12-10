"""Staff rota migrations 55-59 (group 10).

Staff, shift definitions, dated assignments, clock entries, and
leave requests. Assignment rows snapshot the shift window, paid
minutes, break, and hourly rate at assignment time, so later shift
or staff edits never rewrite a published rota or its pay basis.
Shift wall times are yard-local; assignment ``starts_at``/``ends_at``
are local ISO text for interval maths, while clock entries carry
UTC ISO timestamps with ``Z`` like every other recorded event.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

ROTA_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        55,
        "staff",
        _table(
            "staff",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "role TEXT NOT NULL CHECK (role IN "
            "('groom', 'instructor', 'manager', 'yard_hand')), "
            "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
            "max_hours_week_x100 INTEGER NOT NULL "
            "CHECK (max_hours_week_x100 BETWEEN 1 AND 16800), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'inactive')), " + _META,
            "CREATE INDEX idx_staff_status ON staff (status, role, name)",
            "CREATE INDEX idx_staff_name ON staff (name, id)",
        ),
    ),
    Migration(
        56,
        "shifts",
        _table(
            "shifts",
            "id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "starts_time TEXT NOT NULL CHECK (length(starts_time) = 5), "
            "ends_time TEXT NOT NULL CHECK (length(ends_time) = 5), "
            "break_min INTEGER NOT NULL CHECK (break_min BETWEEN 0 AND 240), "
            "overnight INTEGER NOT NULL CHECK (overnight IN (0, 1)), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'inactive')), " + _META,
            "CREATE INDEX idx_shifts_status ON shifts (status, code)",
        ),
    ),
)
