"""Assignment changes: swaps and absences (migration 57).

A swap marks the original assignment ``swapped`` and creates a new
planned assignment for the replacement staff member on the same
shift and date, re-running every assignment rule (overlap, rest,
leave, weekly cap) for the replacement inside the same transaction.
An absent assignment is terminal and unpaid. Neither operation
rewrites history: the original row stays queryable and audited.
See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.records import utc_now_iso
from hoofline.rota_assignments import insert_assignment, validate_assignment
from hoofline.rota_common import (
    ASSIGNMENT_TRANSITIONS,
    active_staff,
    audit,
    check_transition,
    fetch_assignment,
)
from hoofline.rota_views import assignment_view
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_text


def mark_absent(
    store: Store, *, actor: str, ref: str, reason: str | None = None
) -> dict[str, object]:
    """Mark a planned assignment absent; it earns no pay."""
    who = require_actor(actor)
    clean_reason = optional_text(reason, "reason")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_assignment(conn, ref)
        check_transition(ASSIGNMENT_TRANSITIONS, "assignment", str(row["status"]), "absent")
        entry = conn.execute(
            "SELECT id FROM time_entries WHERE assignment_id = ?", (row["id"],)
        ).fetchone()
        if entry is not None:
            raise ConflictError("assignment has a time entry; cannot mark absent", detail=ref)
        conn.execute(
            "UPDATE rota_assignments SET status = 'absent', absent_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_reason, stamp, who, row["id"]),
        )
        audit(conn, who, "rota.absent", str(row["ref"]), {"reason": clean_reason}, stamp)
        updated = fetch_assignment(conn, str(row["ref"]))
    return assignment_view(updated)


def swap_assignment(
    store: Store,
    *,
    actor: str,
    ref: str,
    staff_ref: str,
    reason: str,
    overtime: bool = False,
    overtime_reason: str | None = None,
) -> dict[str, object]:
    """Swap a planned assignment to a replacement staff member.

    Returns the new assignment; the original is ``swapped`` and
    linked from the replacement via ``swapped_from_id``. The
    original snapshot window is preserved even if the shift
    definition has since been redefined.
    """
    who = require_actor(actor)
    clean_reason = require_text(reason, "reason")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        original = fetch_assignment(conn, ref)
        check_transition(ASSIGNMENT_TRANSITIONS, "assignment", str(original["status"]), "swapped")
        replacement = active_staff(conn, staff_ref)
        if int(str(replacement["id"])) == int(str(original["staff_id"])):
            raise ConflictError("replacement is already assigned", detail=staff_ref)
        shift = {
            "id": original["shift_id"],
            "code": original["shift_code"],
            "starts_time": str(original["starts_at"])[11:16],
            "ends_time": str(original["ends_at"])[11:16],
            "break_min": original["break_min"],
            "overnight": int(str(original["ends_at"])[:10] != str(original["date"])),
            "status": "active",
        }
        day = str(original["date"])
        window = validate_assignment(conn, replacement, shift, day, overtime, overtime_reason)
        conn.execute(
            "UPDATE rota_assignments SET status = 'swapped', swap_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_reason, stamp, who, original["id"]),
        )
        new_ref = insert_assignment(
            conn,
            staff=replacement,
            shift=shift,
            day=day,
            window=window,
            actor=who,
            stamp=stamp,
            swapped_from_id=int(str(original["id"])),
            swap_reason=clean_reason,
        )
        audit(conn, who, "rota.swap_out", str(original["ref"]), {"to": new_ref}, stamp)
        audit(
            conn,
            who,
            "rota.swap_in",
            new_ref,
            {"from": original["ref"], "reason": clean_reason},
            stamp,
        )
        row = fetch_assignment(conn, new_ref)
    return assignment_view(row)
