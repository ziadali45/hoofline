"""Row views for assignments, leave, and time entries (group 10).

Views are the exact field sets mirrored by text and ``--json``
CLI output. Money is integer USD cents; entry pay is rounded
half-up per entry. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

from datetime import date

from hoofline.records import meta_view as meta
from hoofline.rota_common import parse_clock
from hoofline.validation import round_half_up_div


def assignment_view(row: dict[str, object]) -> dict[str, object]:
    """Assignment with joined staff/shift labels when present."""
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "staff_id": int(str(row["staff_id"])),
        "staff_ref": row.get("staff_ref"),
        "staff_name": row.get("staff_name"),
        "shift_id": int(str(row["shift_id"])),
        "shift_code": row.get("shift_code"),
        "date": str(row["date"]),
        "starts_at": str(row["starts_at"]),
        "ends_at": str(row["ends_at"]),
        "minutes": int(str(row["minutes"])),
        "break_min": int(str(row["break_min"])),
        "hourly_cents": int(str(row["hourly_cents"])),
        "status": str(row["status"]),
        "overtime": bool(int(str(row["overtime"]))),
        "overtime_reason": row["overtime_reason"],
        "swapped_from_id": row["swapped_from_id"],
        "swap_reason": row["swap_reason"],
        "absent_reason": row["absent_reason"],
        **meta(row),
    }


def leave_view(row: dict[str, object]) -> dict[str, object]:
    days = (
        date.fromisoformat(str(row["to_date"])) - date.fromisoformat(str(row["from_date"]))
    ).days + 1
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "staff_id": int(str(row["staff_id"])),
        "staff_ref": row.get("staff_ref"),
        "staff_name": row.get("staff_name"),
        "from_date": str(row["from_date"]),
        "to_date": str(row["to_date"]),
        "days": days,
        "kind": str(row["kind"]),
        "status": str(row["status"]),
        "reason": row["reason"],
        "decided_by": row["decided_by"],
        "decided_at": row["decided_at"],
        "cancel_reason": row["cancel_reason"],
        **meta(row),
    }


def entry_view(row: dict[str, object]) -> dict[str, object]:
    elapsed = None
    if row["clock_out"] is not None:
        start = parse_clock(str(row["clock_in"]), "clock_in")
        end = parse_clock(str(row["clock_out"]), "clock_out")
        elapsed = int((end - start).total_seconds()) // 60
    return {
        "id": int(str(row["id"])),
        "assignment_id": int(str(row["assignment_id"])),
        "assignment_ref": row.get("assignment_ref"),
        "staff_ref": row.get("staff_ref"),
        "clock_in": str(row["clock_in"]),
        "clock_out": row["clock_out"],
        "elapsed_minutes": elapsed,
        "status": str(row["status"]),
        "approved_minutes": row["approved_minutes"],
        "approved_by": row["approved_by"],
        "approved_at": row["approved_at"],
        "hourly_cents": int(str(row["hourly_cents"])),
        "pay_cents": (
            round_half_up_div(int(str(row["approved_minutes"])) * int(str(row["hourly_cents"])), 60)
            if row["approved_minutes"] is not None
            else None
        ),
        **meta(row),
    }
