"""Leave requests (migration 59): annual, sick, and unpaid leave.

State machine: ``requested -> approved|declined`` and
``approved -> cancelled``. A request may not overlap the same staff
member's requested or approved leave, approving may not strand a
live assignment inside the leave window, and assigning inside
approved leave is a conflict (see rota_assignments.check_leave).
Dates are inclusive yard dates. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.rota_common import (
    LEAVE_FROM,
    LEAVE_KINDS,
    LEAVE_SELECT,
    LEAVE_STATUSES,
    LEAVE_TRANSITIONS,
    active_staff,
    audit,
    check_period,
    check_transition,
    fetch_leave,
    paged,
    total,
)
from hoofline.rota_views import leave_view
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_choice

MAX_LEAVE_DAYS = 366


def _check_overlap(conn: sqlite3.Connection, staff_id: int, start: str, end: str) -> None:
    row = conn.execute(
        "SELECT ref FROM leave_requests WHERE staff_id = ?"
        " AND status IN ('requested', 'approved')"
        " AND from_date <= ? AND to_date >= ? ORDER BY from_date LIMIT 1",
        (staff_id, end, start),
    ).fetchone()
    if row is not None:
        raise ConflictError("leave overlaps an existing request", detail=str(row[0]))


def request_leave(
    store: Store,
    *,
    actor: str,
    staff_ref: str,
    from_date: str,
    to_date: str,
    kind: str,
    reason: str | None = None,
) -> dict[str, object]:
    """Record a requested leave span for an active staff member."""
    who = require_actor(actor)
    start, end = check_period(from_date, to_date)
    clean_kind = require_choice(kind, "kind", LEAVE_KINDS)
    clean_reason = optional_text(reason, "reason")
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    if days > MAX_LEAVE_DAYS:
        raise ValidationError("leave span too long", detail=f"{days} days")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        staff = active_staff(conn, staff_ref)
        _check_overlap(conn, int(str(staff["id"])), start, end)
        ref = new_reference("LVE")
        conn.execute(
            "INSERT INTO leave_requests (ref, staff_id, from_date, to_date, kind,"
            " status, reason, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 'requested', ?, ?, ?, ?, ?)",
            (ref, staff["id"], start, end, clean_kind, clean_reason, stamp, who, stamp, who),
        )
        audit(conn, who, "leave.request", ref, {"staff": staff["ref"], "kind": clean_kind}, stamp)
        row = fetch_leave(conn, ref)
    return leave_view(row)


def _check_no_live_assignments(conn: sqlite3.Connection, leave: dict[str, object]) -> None:
    """Approving leave must not strand a planned/worked assignment."""
    day_after = (date.fromisoformat(str(leave["to_date"])) + timedelta(days=1)).isoformat()
    row = conn.execute(
        "SELECT ref FROM rota_assignments WHERE staff_id = ?"
        " AND status IN ('planned', 'worked')"
        " AND starts_at < ? AND ends_at > ? ORDER BY starts_at LIMIT 1",
        (leave["staff_id"], f"{day_after}T00:00:00", f"{leave['from_date']}T00:00:00"),
    ).fetchone()
    if row is not None:
        raise ConflictError(
            "live assignment inside leave window; swap or mark absent first",
            detail=str(row[0]),
        )


def decide_leave(
    store: Store, *, actor: str, ref: str, status: str, reason: str | None = None
) -> dict[str, object]:
    """Approve, decline, or cancel leave per the state machine."""
    who = require_actor(actor)
    target = require_choice(status, "status", LEAVE_STATUSES)
    clean_reason = optional_text(reason, "reason")
    if clean_reason is not None and target != "cancelled":
        raise ValidationError("reason only applies when cancelling leave")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_leave(conn, ref)
        check_transition(LEAVE_TRANSITIONS, "leave", str(row["status"]), target)
        if target == "approved":
            _check_no_live_assignments(conn, row)
        conn.execute(
            "UPDATE leave_requests SET status = ?, decided_by = ?, decided_at = ?,"
            " cancel_reason = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, who, stamp, clean_reason, stamp, who, row["id"]),
        )
        audit(conn, who, f"leave.{target}", str(row["ref"]), {}, stamp)
        updated = fetch_leave(conn, str(row["ref"]))
    return leave_view(updated)


def get_leave(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return leave_view(fetch_leave(conn, ref))


_SORTS = {"from_date": "l.from_date", "ref": "l.ref", "status": "l.status"}


def list_leave(
    store: Store,
    *,
    page: Page,
    sort: str = "from_date",
    staff_ref: str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """Paged leave requests; exact filters, allow-list sort."""
    clauses: list[str] = []
    params: list[object] = []
    if staff_ref is not None:
        clauses.append("s.ref = ?")
        params.append(staff_ref)
    if status is not None:
        clauses.append("l.status = ?")
        params.append(require_choice(status, "status", LEAVE_STATUSES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = paged(
        store,
        select=LEAVE_SELECT,
        from_where=f"{LEAVE_FROM}{where}",
        params=tuple(params),
        order="l.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, f"{LEAVE_FROM}{where}", tuple(params))
    return page_of([leave_view(row) for row in rows], count, page)
