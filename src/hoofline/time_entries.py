"""Time entries (migration 58): clock in/out and approval.

One entry per assignment. Clock timestamps are UTC ISO at whole
minute precision. Clocking out moves the assignment to ``worked``;
approval fixes ``approved_minutes`` (elapsed minus the assignment's
break snapshot unless the approver records fewer) and is the only
basis for pay: ``round_half_up(approved_minutes * hourly / 60)``
per entry, in USD cents. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, page_of, utc_now_iso
from hoofline.rota_common import (
    ASSIGNMENT_TRANSITIONS,
    ENTRY_FROM,
    ENTRY_SELECT,
    ENTRY_STATUSES,
    audit,
    check_transition,
    entry_view,
    fetch_assignment,
    fetch_entry,
    paged,
    parse_clock,
    total,
)
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int

MAX_ENTRY_MINUTES = 24 * 60


def clock_in(store: Store, *, actor: str, assignment_ref: str, at: str) -> dict[str, object]:
    """Open a time entry for a planned assignment."""
    who = require_actor(actor)
    moment = parse_clock(at, "clock_in")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        assignment = fetch_assignment(conn, assignment_ref)
        if assignment["status"] != "planned":
            raise ConflictError(
                f"assignment is {assignment['status']}, not planned", detail=assignment_ref
            )
        existing = conn.execute(
            "SELECT id FROM time_entries WHERE assignment_id = ?", (assignment["id"],)
        ).fetchone()
        if existing is not None:
            raise ConflictError("assignment already has a time entry", detail=assignment_ref)
        conn.execute(
            "INSERT INTO time_entries (assignment_id, clock_in, status, hourly_cents,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, 'open', ?, ?, ?, ?, ?)",
            (
                assignment["id"], moment.isoformat().replace("+00:00", "Z"),
                assignment["hourly_cents"], stamp, who, stamp, who,
            ),
        )
        audit(conn, who, "rota.clock_in", assignment_ref, {}, stamp)
        row = fetch_entry(conn, assignment_ref)
    return entry_view(row)
