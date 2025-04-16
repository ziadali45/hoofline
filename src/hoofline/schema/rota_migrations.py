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
    Migration(
        57,
        "rota_assignments",
        _table(
            "rota_assignments",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "staff_id INTEGER NOT NULL REFERENCES staff (id), "
            "shift_id INTEGER NOT NULL REFERENCES shifts (id), "
            "date TEXT NOT NULL, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, "
            "minutes INTEGER NOT NULL CHECK (minutes BETWEEN 1 AND 960), "
            "break_min INTEGER NOT NULL CHECK (break_min BETWEEN 0 AND 240), "
            "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
            "status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN "
            "('planned', 'worked', 'absent', 'swapped')), "
            "overtime INTEGER NOT NULL DEFAULT 0 CHECK (overtime IN (0, 1)), "
            "overtime_reason TEXT, "
            "swapped_from_id INTEGER REFERENCES rota_assignments (id), "
            "swap_reason TEXT, absent_reason TEXT, " + _META + ", "
            "CHECK (ends_at > starts_at), "
            "CHECK ((overtime = 1) = (overtime_reason IS NOT NULL))",
            "CREATE INDEX idx_rota_staff_date ON rota_assignments (staff_id, date, status)",
            "CREATE INDEX idx_rota_date ON rota_assignments (date, status)",
            "CREATE INDEX idx_rota_shift ON rota_assignments (shift_id, date)",
            "CREATE INDEX idx_rota_window ON rota_assignments (staff_id, starts_at, ends_at)",
        ),
    ),
)
