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
from hoofline.schema.base import enum_check as _in
from hoofline.schema.base import fk as _fk
from hoofline.schema.base import index as _index

ROTA_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        55,
        "staff",
        _table(
            "staff",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "role TEXT NOT NULL "
            + _in("role", ("groom", "instructor", "manager", "yard_hand"))
            + ", hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
            "max_hours_week_x100 INTEGER NOT NULL "
            "CHECK (max_hours_week_x100 BETWEEN 1 AND 16800), "
            "status TEXT NOT NULL DEFAULT 'active' "
            + _in("status", ("active", "inactive"))
            + ", "
            + _META,
            _index("idx_staff_status", "staff", "status, role, name"),
            _index("idx_staff_name", "staff", "name, id"),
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
            + _in("status", ("active", "inactive"))
            + ", "
            + _META,
            _index("idx_shifts_status", "shifts", "status, code"),
        ),
    ),
    Migration(
        57,
        "rota_assignments",
        _table(
            "rota_assignments",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + _fk("staff_id", "staff")
            + _fk("shift_id", "shifts")
            + "date TEXT NOT NULL, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, "
            "minutes INTEGER NOT NULL CHECK (minutes BETWEEN 1 AND 960), "
            "break_min INTEGER NOT NULL CHECK (break_min BETWEEN 0 AND 240), "
            "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
            "status TEXT NOT NULL DEFAULT 'planned' "
            + _in("status", ("planned", "worked", "absent", "swapped"))
            + ", "
            "overtime INTEGER NOT NULL DEFAULT 0 CHECK (overtime IN (0, 1)), "
            "overtime_reason TEXT, "
            "swapped_from_id INTEGER REFERENCES rota_assignments (id), "
            "swap_reason TEXT, absent_reason TEXT, " + _META + ", "
            "CHECK (ends_at > starts_at), "
            "CHECK ((overtime = 1) = (overtime_reason IS NOT NULL))",
            _index("idx_rota_staff_date", "rota_assignments", "staff_id, date, status"),
            _index("idx_rota_date", "rota_assignments", "date, status"),
            _index("idx_rota_shift", "rota_assignments", "shift_id, date"),
            _index("idx_rota_window", "rota_assignments", "staff_id, starts_at, ends_at"),
        ),
    ),
    Migration(
        58,
        "time_entries",
        _table(
            "time_entries",
            "id INTEGER PRIMARY KEY, "
            + _fk("assignment_id", "rota_assignments")
            + "clock_in TEXT NOT NULL, clock_out TEXT, "
            "status TEXT NOT NULL DEFAULT 'open' "
            + _in("status", ("open", "closed", "approved"))
            + ", approved_minutes INTEGER CHECK (approved_minutes > 0), "
            "approved_by TEXT, approved_at TEXT, "
            "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), " + _META + ", "
            "CHECK (clock_out IS NULL OR clock_out > clock_in), "
            "CHECK ((status = 'approved') = (approved_by IS NOT NULL)), "
            "CHECK ((status = 'open') = (clock_out IS NULL))",
            _index("idx_time_entries_assignment", "time_entries", "assignment_id", unique=True),
            _index("idx_time_entries_status", "time_entries", "status, clock_in"),
        ),
    ),
    Migration(
        59,
        "leave_requests",
        _table(
            "leave_requests",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + _fk("staff_id", "staff")
            + "from_date TEXT NOT NULL, to_date TEXT NOT NULL, "
            "kind TEXT NOT NULL "
            + _in("kind", ("annual", "sick", "unpaid"))
            + ", status TEXT NOT NULL DEFAULT 'requested' "
            + _in("status", ("requested", "approved", "declined", "cancelled"))
            + ", reason TEXT, decided_by TEXT, decided_at TEXT, cancel_reason TEXT, "
            + _META
            + ", CHECK (to_date >= from_date)",
            _index("idx_leave_staff", "leave_requests", "staff_id, from_date, to_date"),
            _index("idx_leave_status", "leave_requests", "status, from_date"),
        ),
    ),
)
