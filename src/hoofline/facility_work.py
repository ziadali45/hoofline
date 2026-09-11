"""Facility work orders: raise, assign, run, complete, cancel.

Raised ``open`` against one asset, assigned to a contractor for
a scheduled day (insurance must cover that day), then started,
held, completed with a note, or cancelled with a reason.
Starting parks the asset in ``maintenance``; finishing the last
live job returns it to ``active``. See docs/facilities.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.facility_common import (
    WORK_TRANSITIONS,
    Page,
    audit,
    check_contractor_assignable,
    check_transition,
    choice_filters,
    fetch_joined,
    fetch_ref,
    meta,
    new_reference,
    note_rule,
    paged_view,
    ref_filter,
    update_row,
    utc_now_iso,
    where_of,
)
from hoofline.facility_common import label_fields as _label_fields
from hoofline.facility_common import parse_today as _parse_today
from hoofline.schema.facility_migrations import PRIORITIES, WORK_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_money_cents,
    require_text,
)

_FROM = (
    "facility_work_orders w JOIN facility_assets a ON a.id = w.asset_id"
    " LEFT JOIN facility_contractors c ON c.id = w.contractor_id"
)
_SELECT = (
    "SELECT w.*, a.ref AS asset_ref, a.name AS asset_name,"
    " c.ref AS contractor_ref, c.name AS contractor_name,"
    " c.insurance_expires_on AS contractor_insurance_expires_on,"
    " COALESCE((SELECT SUM(amount_cents) FROM facility_costs"
    " WHERE work_order_id = w.id AND status = 'recorded'), 0) AS actual_cents"
    " FROM " + _FROM
)


def work_view(row: dict[str, object], *, today: str | None = None) -> dict[str, object]:
    estimated = int(str(row["estimated_cents"]))
    actual = int(str(row.get("actual_cents") or 0))
    insurance = row.get("contractor_insurance_expires_on")
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        **_label_fields(row, "asset"),
        **_label_fields(row, "contractor"),
        "title": str(row["title"]),
        "description": row["description"],
        "priority": str(row["priority"]),
        "status": str(row["status"]),
        "scheduled_on": row["scheduled_on"],
        "due_on": str(row["due_on"]),
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "completion_note": row["completion_note"],
        "cancel_reason": row["cancel_reason"],
        "estimated_cents": estimated,
        "actual_cents": actual,
        "variance_cents": actual - estimated,
        "over_estimate": actual > estimated,
        "insurance_covers_due": bool(insurance and str(insurance) >= str(row["due_on"])),
        "overdue": bool(
            today
            and row["status"] in ("open", "scheduled", "in_progress", "on_hold")
            and str(row["due_on"]) < today
        ),
        **meta(row),
    }


def fetch_work(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined work-order row by ref; NotFoundError when absent."""
    return fetch_joined(conn, "work order", ref, _SELECT, "w")


def insert_work(
    conn: sqlite3.Connection,
    *,
    actor: str,
    asset: dict[str, object],
    title: str,
    description: str | None,
    priority: str,
    due_on: str,
    estimated_cents: int,
    stamp: str,
) -> str:
    """Insert one open work order; shared by raise and inspection
    failure follow-up. Inputs arrive already validated."""
    if asset["status"] == "retired":
        raise ConflictError("retired asset takes no new work", detail=str(asset["ref"]))
    ref = new_reference("WOR")
    conn.execute(
        "INSERT INTO facility_work_orders (ref, asset_id, title, description, priority,"
        " status, due_on, estimated_cents, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)",
        (
            ref,
            asset["id"],
            title,
            description,
            priority,
            due_on,
            estimated_cents,
            stamp,
            actor,
            stamp,
            actor,
        ),
    )
    audit(
        conn,
        actor,
        "facility.work.add",
        ref,
        {
            "asset_ref": asset["ref"],
            "priority": priority,
            "due_on": due_on,
            "estimated_cents": estimated_cents,
        },
        stamp,
    )
    return ref


def add_work_order(
    store: Store,
    *,
    actor: str,
    asset_ref: str,
    title: str,
    description: str | None,
    priority: str,
    due_on: str,
    estimated_cents: int,
) -> dict[str, object]:
    """Raise an open work order against a non-retired asset."""
    who = require_actor(actor)
    clean_title = require_text(title, "title", max_length=160)
    clean_description = optional_text(description, "description", max_length=1000)
    clean_priority = require_choice(priority, "priority", PRIORITIES)
    due = parse_iso_date(due_on, "due_on")
    estimated = require_money_cents(estimated_cents, "estimated_cents")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        asset = fetch_ref(conn, "facility asset", asset_ref)
        ref = insert_work(
            conn,
            actor=who,
            asset=asset,
            title=clean_title,
            description=clean_description,
            priority=clean_priority,
            due_on=due,
            estimated_cents=estimated,
            stamp=stamp,
        )
        return work_view(fetch_work(conn, ref))


def get_work_order(store: Store, ref: str, *, today: str | None = None) -> dict[str, object]:
    with store.transaction() as conn:
        return work_view(fetch_work(conn, ref), today=_parse_today(today))


def _move(
    conn: sqlite3.Connection,
    row: dict[str, object],
    fields: dict[str, object],
    *,
    actor: str,
    stamp: str,
    action: str,
    detail: dict[str, object],
) -> dict[str, object]:
    """One stamped work-order update plus its audit entry and view."""
    update_row(conn, "facility_work_orders", row["id"], fields, stamp=stamp, actor=actor)
    audit(conn, actor, action, str(row["ref"]), detail, stamp)
    return work_view(fetch_work(conn, str(row["ref"])))


def assign_work_order(
    store: Store, *, actor: str, ref: str, contractor_ref: str, scheduled_on: str
) -> dict[str, object]:
    """Schedule (or reschedule) with an insured active contractor."""
    who = require_actor(actor)
    scheduled = parse_iso_date(scheduled_on, "scheduled_on")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_work(conn, ref)
        if row["status"] not in ("open", "scheduled"):
            check_transition(WORK_TRANSITIONS, "work order", str(row["status"]), "scheduled")
        if scheduled > str(row["due_on"]):
            raise ValidationError("scheduled_on must not follow due_on", detail=scheduled)
        contractor = fetch_ref(conn, "contractor", contractor_ref)
        check_contractor_assignable(contractor, scheduled)
        return _move(
            conn,
            row,
            {"contractor_id": contractor["id"], "scheduled_on": scheduled, "status": "scheduled"},
            actor=who,
            stamp=stamp,
            action="facility.work.assign",
            detail={
                "contractor_ref": contractor["ref"],
                "scheduled_on": scheduled,
                "from": row["status"],
            },
        )


def unassign_work_order(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    """Return a scheduled job to open, clearing contractor and day."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_work(conn, ref)
        check_transition(WORK_TRANSITIONS, "work order", str(row["status"]), "open")
        return _move(
            conn,
            row,
            {"contractor_id": None, "scheduled_on": None, "status": "open"},
            actor=who,
            stamp=stamp,
            action="facility.work.unassign",
            detail={"contractor_ref": row["contractor_ref"]},
        )


def _asset_status_if(
    conn: sqlite3.Connection,
    asset_id: object,
    target: str,
    current: str,
    *,
    stamp: str,
    actor: str,
    guard: str = "",
) -> None:
    """Move an asset between two statuses, only from ``current``."""
    conn.execute(
        f"UPDATE facility_assets SET status = ?, updated_at = ?, updated_by = ?"
        f" WHERE id = ? AND status = ?{guard}",
        (target, stamp, actor, asset_id, current),
    )


def _park_asset(conn: sqlite3.Connection, asset_id: object, *, stamp: str, actor: str) -> None:
    """An active asset under live work reads ``maintenance``."""
    _asset_status_if(conn, asset_id, "maintenance", "active", stamp=stamp, actor=actor)


def start_work_order(
    store: Store, *, actor: str, ref: str, at: str | None = None
) -> dict[str, object]:
    """Start a scheduled job or resume a held one; ``started_at``
    is stamped once and the asset parks in ``maintenance``."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    started = parse_iso_datetime(at, "at") if at is not None else stamp
    with store.transaction() as conn:
        row = fetch_work(conn, ref)
        check_transition(WORK_TRANSITIONS, "work order", str(row["status"]), "in_progress")
        _park_asset(conn, row["asset_id"], stamp=stamp, actor=who)
        return _move(
            conn,
            row,
            {"status": "in_progress", "started_at": row["started_at"] or started},
            actor=who,
            stamp=stamp,
            action="facility.work.start",
            detail={"from": row["status"], "asset_ref": row["asset_ref"]},
        )


def hold_work_order(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Hold an in-progress job; the reason rides the audit entry."""
    who = require_actor(actor)
    clean_reason = require_text(reason, "reason", max_length=500)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_work(conn, ref)
        check_transition(WORK_TRANSITIONS, "work order", str(row["status"]), "on_hold")
        return _move(
            conn,
            row,
            {"status": "on_hold"},
            actor=who,
            stamp=stamp,
            action="facility.work.hold",
            detail={"reason": clean_reason},
        )


def _release_asset(
    conn: sqlite3.Connection, row: dict[str, object], *, stamp: str, actor: str
) -> None:
    """Back to ``active`` when no other live job holds the asset."""
    others = conn.execute(
        "SELECT COUNT(*) FROM facility_work_orders WHERE asset_id = ? AND id != ?"
        " AND status IN ('in_progress', 'on_hold')",
        (row["asset_id"], row["id"]),
    ).fetchone()[0]
    if not others:
        _asset_status_if(
            conn,
            row["asset_id"],
            "active",
            "maintenance",
            stamp=stamp,
            actor=actor,
            guard=" AND condition != 'unsafe'",
        )


def complete_work_order(
    store: Store, *, actor: str, ref: str, note: str, at: str | None = None
) -> dict[str, object]:
    """Complete an in-progress job with a note; releases the asset."""
    who = require_actor(actor)
    clean_note = note_rule(note, required=True, label="completed work order")
    stamp = utc_now_iso()
    completed = parse_iso_datetime(at, "at") if at is not None else stamp
    with store.transaction() as conn:
        row = fetch_work(conn, ref)
        check_transition(WORK_TRANSITIONS, "work order", str(row["status"]), "completed")
        if completed < str(row["started_at"]):
            raise ValidationError("completed_at must not precede started_at", detail=completed)
        _release_asset(conn, row, stamp=stamp, actor=who)
        return _move(
            conn,
            row,
            {"status": "completed", "completed_at": completed, "completion_note": clean_note},
            actor=who,
            stamp=stamp,
            action="facility.work.complete",
            detail={
                "note": clean_note,
                "actual_cents": row["actual_cents"],
                "estimated_cents": row["estimated_cents"],
            },
        )


def cancel_work_order(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Cancel any live job with a reason; releases the asset."""
    who = require_actor(actor)
    clean_reason = note_rule(reason, required=True, label="cancelled work order")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_work(conn, ref)
        check_transition(WORK_TRANSITIONS, "work order", str(row["status"]), "cancelled")
        _release_asset(conn, row, stamp=stamp, actor=who)
        return _move(
            conn,
            row,
            {"status": "cancelled", "cancel_reason": clean_reason},
            actor=who,
            stamp=stamp,
            action="facility.work.cancel",
            detail={"reason": clean_reason, "from": row["status"]},
        )


_SORTS = {
    "ref": "w.ref",
    "due_on": "w.due_on",
    "scheduled_on": "w.scheduled_on",
    "priority": "w.priority",
    "status": "w.status",
    "estimated_cents": "w.estimated_cents",
}


def list_work_orders(
    store: Store,
    *,
    page: Page,
    sort: str = "due_on",
    status: str | None = None,
    priority: str | None = None,
    asset_ref: str | None = None,
    contractor_ref: str | None = None,
    overdue_on: str | None = None,
) -> dict[str, object]:
    """Paged work orders; ``overdue_on`` keeps live jobs past due."""
    clauses, params = choice_filters(
        (("w.status", status, WORK_STATUSES), ("w.priority", priority, PRIORITIES))
    )
    ref_filter(clauses, params, "a.ref", asset_ref, "asset ref")
    ref_filter(clauses, params, "c.ref", contractor_ref, "contractor ref")
    if overdue_on is not None:
        clauses.append(
            "w.due_on < ? AND w.status IN ('open', 'scheduled', 'in_progress', 'on_hold')"
        )
        params.append(parse_iso_date(overdue_on, "overdue_on"))
    where = where_of(clauses)
    return paged_view(
        store,
        alias="w",
        from_where=_FROM + where,
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        select=_SELECT,
        where=where,
        view=lambda row: work_view(row, today=overdue_on),
    )
