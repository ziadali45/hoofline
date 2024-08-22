"""Professional visits to a horse (migration 41).

Lifecycle: ``scheduled -> confirmed -> completed``, with
``scheduled|confirmed -> cancelled`` and ``scheduled -> no_show``;
terminal states never move again. Rescheduling cancels the old visit
and creates a new one linked by ``rescheduled_from_id``. A horse and
a professional each have at most one open visit at a time: overlap
uses half-open intervals ``[scheduled_at, ends_at)``, so touching
visits do not conflict. Cost is integer USD cents, recorded at
completion; ``--bill`` with an explicit owner records a
``pending_invoice`` amount until billing (group 5) merges.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from hoofline.errors import ConflictError, ValidationError
from hoofline.health_common import (
    MAX_DURATION_MIN,
    VISIT_KINDS,
    VISIT_STATUSES,
    VISIT_TRANSITIONS,
    audit,
    check_transition,
    meta_view,
    paged,
    row_by_ref,
)
from hoofline.health_common import horse_id as _horse_id
from hoofline.records import Page, new_reference, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_int,
    require_text,
)


def visit_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "horse_id": int(str(row["horse_id"])),
        "professional_id": int(str(row["professional_id"])),
        "scheduled_at": str(row["scheduled_at"]),
        "ends_at": str(row["ends_at"]),
        "duration_min": int(str(row["duration_min"])),
        "kind": str(row["kind"]),
        "status": str(row["status"]),
        "findings": row["findings"],
        "cost_cents": row["cost_cents"],
        "completed_at": row["completed_at"],
        "next_due_on": row["next_due_on"],
        "interval_days": row["interval_days"],
        "bill_requested": bool(int(str(row["bill_requested"]))),
        "bill_owner_id": row["bill_owner_id"],
        "billed_cents": row["billed_cents"],
        "billing_status": str(row["billing_status"]),
        "rescheduled_from_id": row["rescheduled_from_id"],
        "cancellation_reason": row["cancellation_reason"],
        **meta_view(row),
    }


def _ends_at(scheduled_at: str, duration_min: int) -> str:
    start = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
    end = start + timedelta(minutes=duration_min)
    return end.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _check_overlap(
    conn: sqlite3.Connection,
    *,
    horse: int,
    professional_id: int,
    scheduled_at: str,
    ends_at: str,
    exclude_id: int | None = None,
) -> None:
    """Half-open overlap for the horse or the professional, loudly."""
    rows = conn.execute(
        "SELECT ref, horse_id, professional_id FROM visits"
        " WHERE status IN ('scheduled', 'confirmed')"
        " AND scheduled_at < ? AND ends_at > ?"
        " AND (horse_id = ? OR professional_id = ?)"
        " AND (? IS NULL OR id != ?)",
        (ends_at, scheduled_at, horse, professional_id, exclude_id, exclude_id),
    ).fetchall()
    for row in rows:
        who = "horse" if int(row[1]) == horse else "professional"
        raise ConflictError(f"{who} already has a visit overlapping this time", detail=str(row[0]))


def _professional_row(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    row = row_by_ref(conn, "professionals", ref, "professional")
    if row["status"] != "active":
        raise ConflictError("professional is archived", detail=str(row["ref"]))
    return row


def _insert_visit(
    conn: sqlite3.Connection,
    *,
    actor: str,
    horse: int,
    professional_id: int,
    scheduled_at: str,
    duration_min: int,
    kind: str,
    rescheduled_from_id: int | None,
    at: str,
) -> dict[str, object]:
    ends_at = _ends_at(scheduled_at, duration_min)
    _check_overlap(
        conn,
        horse=horse,
        professional_id=professional_id,
        scheduled_at=scheduled_at,
        ends_at=ends_at,
        exclude_id=rescheduled_from_id,
    )
    ref = new_reference("VIS")
    conn.execute(
        "INSERT INTO visits (ref, horse_id, professional_id, scheduled_at,"
        " ends_at, duration_min, kind, status, rescheduled_from_id,"
        " created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?, ?)",
        (
            ref,
            horse,
            professional_id,
            scheduled_at,
            ends_at,
            duration_min,
            kind,
            rescheduled_from_id,
            at,
            actor,
            at,
            actor,
        ),
    )
    audit(
        conn,
        actor,
        "visit.schedule",
        "visit",
        ref,
        {
            "horse_id": horse,
            "professional_id": professional_id,
            "scheduled_at": scheduled_at,
            "kind": kind,
            "rescheduled_from_id": rescheduled_from_id,
        },
        at,
    )
    return row_by_ref(conn, "visits", ref, "visit")


def schedule_visit(
    store: Store,
    *,
    actor: str,
    horse_id: int,
    professional_ref: str,
    scheduled_at: str,
    duration_min: int,
    kind: str,
) -> dict[str, object]:
    """Schedule a visit; duration is explicit, never assumed."""
    who = require_actor(actor)
    horse = _horse_id(horse_id)
    start = parse_iso_datetime(scheduled_at, "scheduled_at")
    duration = require_int(duration_min, "duration_min", minimum=1, maximum=MAX_DURATION_MIN)
    clean_kind = require_choice(kind, "kind", VISIT_KINDS)
    at = utc_now_iso()
    with store.transaction() as conn:
        professional = _professional_row(conn, professional_ref)
        row = _insert_visit(
            conn,
            actor=who,
            horse=horse,
            professional_id=int(str(professional["id"])),
            scheduled_at=start,
            duration_min=duration,
            kind=clean_kind,
            rescheduled_from_id=None,
            at=at,
        )
    return visit_view(row)


def get_visit(store: Store, ref: str) -> dict[str, object]:
    return visit_view(row_by_ref(store.conn, "visits", ref, "visit"))


def _transition(
    store: Store,
    *,
    actor: str,
    ref: str,
    target: str,
    reason: str | None = None,
) -> dict[str, object]:
    who, at = require_actor(actor), utc_now_iso()
    clean_reason = optional_text(reason, "reason")
    if target == "cancelled" and clean_reason is None:
        raise ValidationError("cancelling a visit needs a reason", detail=ref)
    if target != "cancelled" and clean_reason is not None:
        raise ValidationError("reason only applies to cancellation", detail=ref)
    with store.transaction() as conn:
        row = row_by_ref(conn, "visits", ref, "visit")
        check_transition(VISIT_TRANSITIONS, "visit", str(row["status"]), target)
        conn.execute(
            "UPDATE visits SET status = ?, cancellation_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (target, clean_reason, at, who, row["id"]),
        )
        audit(
            conn,
            who,
            f"visit.{target}",
            "visit",
            str(row["ref"]),
            {"from": row["status"], "reason": clean_reason},
            at,
        )
        return visit_view(row_by_ref(conn, "visits", ref, "visit"))


def confirm_visit(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    return _transition(store, actor=actor, ref=ref, target="confirmed")


def cancel_visit(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    return _transition(store, actor=actor, ref=ref, target="cancelled", reason=reason)


def no_show_visit(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    return _transition(store, actor=actor, ref=ref, target="no_show")


def reschedule_visit(
    store: Store,
    *,
    actor: str,
    ref: str,
    scheduled_at: str,
    duration_min: int,
    reason: str,
) -> dict[str, object]:
    """Cancel the old visit and create its linked replacement atomically."""
    who = require_actor(actor)
    start = parse_iso_datetime(scheduled_at, "scheduled_at")
    duration = require_int(duration_min, "duration_min", minimum=1, maximum=MAX_DURATION_MIN)
    clean_reason = require_text(reason, "reason")
    at = utc_now_iso()
    with store.transaction() as conn:
        old = row_by_ref(conn, "visits", ref, "visit")
        check_transition(VISIT_TRANSITIONS, "visit", str(old["status"]), "cancelled")
        conn.execute(
            "UPDATE visits SET status = 'cancelled', cancellation_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_reason, at, who, old["id"]),
        )
        audit(
            conn,
            who,
            "visit.cancelled",
            "visit",
            str(old["ref"]),
            {"from": old["status"], "reason": clean_reason, "reschedule": True},
            at,
        )
        row = _insert_visit(
            conn,
            actor=who,
            horse=int(str(old["horse_id"])),
            professional_id=int(str(old["professional_id"])),
            scheduled_at=start,
            duration_min=duration,
            kind=str(old["kind"]),
            rescheduled_from_id=int(str(old["id"])),
            at=at,
        )
    result = visit_view(row)
    result["rescheduled_from_ref"] = str(old["ref"])
    return result


def list_visits(
    store: Store,
    *,
    page: Page,
    sort: str = "scheduled_at",
    horse_id: int | None = None,
    professional_ref: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> dict[str, object]:
    filters: list[tuple[str, object]] = []
    if horse_id is not None:
        filters.append(("horse_id", _horse_id(horse_id)))
    if professional_ref is not None:
        pro = row_by_ref(store.conn, "professionals", professional_ref, "professional")
        filters.append(("professional_id", int(str(pro["id"]))))
    if status is not None:
        filters.append(("status", require_choice(status, "status", VISIT_STATUSES)))
    if kind is not None:
        filters.append(("kind", require_choice(kind, "kind", VISIT_KINDS)))
    columns = {
        "scheduled_at": "scheduled_at",
        "horse_id": "horse_id",
        "status": "status",
        "kind": "kind",
        "cost_cents": "cost_cents",
        "next_due_on": "next_due_on",
        "id": "id",
    }
    return paged(
        store,
        table="visits",
        filters=filters,
        sort=sort,
        columns=columns,
        page=page,
        view=visit_view,
    )
