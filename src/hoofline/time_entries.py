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
    fetch_assignment,
    fetch_entry,
    paged,
    parse_clock,
    total,
    where_clauses,
)
from hoofline.rota_views import entry_view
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
                assignment["id"],
                moment.isoformat().replace("+00:00", "Z"),
                assignment["hourly_cents"],
                stamp,
                who,
                stamp,
                who,
            ),
        )
        audit(conn, who, "rota.clock_in", assignment_ref, {}, stamp)
        row = fetch_entry(conn, assignment_ref)
    return entry_view(row)


def clock_out(store: Store, *, actor: str, assignment_ref: str, at: str) -> dict[str, object]:
    """Close the open entry; the assignment becomes ``worked``."""
    who = require_actor(actor)
    moment = parse_clock(at, "clock_out")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        assignment = fetch_assignment(conn, assignment_ref)
        entry = fetch_entry(conn, assignment_ref)
        if entry["status"] != "open":
            raise ConflictError(f"time entry is {entry['status']}, not open", detail=assignment_ref)
        started = parse_clock(str(entry["clock_in"]), "clock_in")
        elapsed = int((moment - started).total_seconds()) // 60
        if elapsed < 1:
            raise ValidationError("clock_out must be after clock_in", detail=at)
        if elapsed > MAX_ENTRY_MINUTES:
            raise ValidationError("time entry longer than 24 hours", detail=f"{elapsed} minutes")
        if elapsed <= int(str(assignment["break_min"])):
            raise ValidationError(
                "elapsed time does not exceed the unpaid break",
                detail=f"{elapsed} minutes, break {assignment['break_min']}",
            )
        check_transition(ASSIGNMENT_TRANSITIONS, "assignment", str(assignment["status"]), "worked")
        conn.execute(
            "UPDATE time_entries SET clock_out = ?, status = 'closed',"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (moment.isoformat().replace("+00:00", "Z"), stamp, who, entry["id"]),
        )
        conn.execute(
            "UPDATE rota_assignments SET status = 'worked', updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (stamp, who, assignment["id"]),
        )
        audit(conn, who, "rota.clock_out", assignment_ref, {"elapsed": elapsed}, stamp)
        row = fetch_entry(conn, assignment_ref)
    return entry_view(row)


def approve_entry(
    store: Store, *, actor: str, assignment_ref: str, approved_minutes: int | None = None
) -> dict[str, object]:
    """Approve a closed entry, fixing its paid minutes.

    Defaults to elapsed minus the break snapshot; an approver may
    record fewer minutes (never more) with the value stored as-is.
    """
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        assignment = fetch_assignment(conn, assignment_ref)
        entry = fetch_entry(conn, assignment_ref)
        if entry["status"] != "closed":
            raise ConflictError(
                f"time entry is {entry['status']}, not closed", detail=assignment_ref
            )
        started = parse_clock(str(entry["clock_in"]), "clock_in")
        ended = parse_clock(str(entry["clock_out"]), "clock_out")
        elapsed = int((ended - started).total_seconds()) // 60
        payable = elapsed - int(str(assignment["break_min"]))
        minutes = (
            payable
            if approved_minutes is None
            else require_int(approved_minutes, "approved_minutes", minimum=1, maximum=payable)
        )
        conn.execute(
            "UPDATE time_entries SET status = 'approved', approved_minutes = ?,"
            " approved_by = ?, approved_at = ?, updated_at = ?, updated_by = ?"
            " WHERE id = ?",
            (minutes, who, stamp, stamp, who, entry["id"]),
        )
        audit(conn, who, "rota.approve", assignment_ref, {"minutes": minutes}, stamp)
        row = fetch_entry(conn, assignment_ref)
    return entry_view(row)


def get_entry(store: Store, assignment_ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return entry_view(fetch_entry(conn, assignment_ref))


_SORTS = {"clock_in": "e.clock_in", "status": "e.status"}


def list_entries(
    store: Store,
    *,
    page: Page,
    sort: str = "clock_in",
    staff_ref: str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """Paged time entries; exact filters, allow-list sort."""
    where, params = where_clauses(
        [
            ("s.ref = ?", staff_ref),
            (
                "e.status = ?",
                require_choice(status, "status", ENTRY_STATUSES) if status is not None else None,
            ),
        ]
    )
    rows = paged(
        store,
        select=ENTRY_SELECT,
        from_where=f"{ENTRY_FROM}{where}",
        params=params,
        order="e.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, f"{ENTRY_FROM}{where}", params)
    return page_of([entry_view(row) for row in rows], count, page)
