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
    assignment_view,
    audit,
    check_transition,
    fetch_assignment,
    fetch_shift,
)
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
