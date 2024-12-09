"""Completing and rescheduling visits (migration 41).

Completion records findings and explicit USD-cent cost, computes
``next_due_on`` from the completion date plus an explicit interval
(or validates an explicit date against it), and with ``bill`` plus
an explicit owner records a ``pending_invoice`` amount: billing
(group 5) has not merged, so no invoice row is invented here.
"""

from __future__ import annotations

from datetime import datetime

from hoofline.errors import ValidationError
from hoofline.health_common import (
    MAX_DURATION_MIN,
    VISIT_TRANSITIONS,
    add_days,
    audit,
    check_transition,
    row_by_ref,
    yard_date,
)
from hoofline.health_common import interval_days as _interval_days
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_datetime,
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)
from hoofline.visits import _insert_visit, visit_view


def _completion_plan(
    *,
    completed_at: str,
    interval: int | None,
    next_due_on: str | None,
    bill: bool,
    bill_owner_id: int | None,
) -> tuple[str | None, int | None]:
    """Resolve next-due and billing owner; contradictions fail loudly."""
    if bill and bill_owner_id is None:
        raise ValidationError("billing a visit needs --bill-owner-id")
    if not bill and bill_owner_id is not None:
        raise ValidationError("--bill-owner-id needs --bill")
    owner = (
        require_int(bill_owner_id, "bill_owner_id", minimum=1)
        if bill and bill_owner_id is not None
        else None
    )
    clean_interval = _interval_days(interval) if interval is not None else None
    completed_date = datetime.fromisoformat(completed_at.replace("Z", "+00:00")).date()
    computed = add_days(completed_date, clean_interval) if clean_interval else None
    if next_due_on is not None:
        explicit = yard_date(next_due_on, "next_due_on").isoformat()
        if explicit <= completed_date.isoformat():
            raise ValidationError("next_due_on must be after completion")
        if computed is not None and computed != explicit:
            raise ValidationError(
                "next_due_on disagrees with interval_days",
                detail=f"{explicit} != {computed}",
            )
        return explicit, owner
    return computed, owner


def complete_visit(
    store: Store,
    *,
    actor: str,
    ref: str,
    findings: str,
    cost_cents: int,
    completed_at: str | None = None,
    interval_days: int | None = None,
    next_due_on: str | None = None,
    bill: bool = False,
    bill_owner_id: int | None = None,
) -> dict[str, object]:
    """Complete a confirmed visit; cost is explicit USD cents >= 0."""
    who = require_actor(actor)
    clean_findings = require_text(findings, "findings", max_length=2000)
    cost = require_money_cents(cost_cents, "cost_cents")
    done_at = (
        parse_iso_datetime(completed_at, "completed_at")
        if completed_at is not None
        else utc_now_iso()
    )
    due, owner = _completion_plan(
        completed_at=done_at,
        interval=interval_days,
        next_due_on=next_due_on,
        bill=bill,
        bill_owner_id=bill_owner_id,
    )
    with store.transaction() as conn:
        row = row_by_ref(conn, "visits", ref, "visit")
        check_transition(VISIT_TRANSITIONS, "visit", str(row["status"]), "completed")
        if done_at < str(row["scheduled_at"]):
            raise ValidationError("completed_at is before scheduled_at", detail=ref)
        conn.execute(
            "UPDATE visits SET status = 'completed', findings = ?,"
            " cost_cents = ?, completed_at = ?, next_due_on = ?,"
            " interval_days = ?, bill_requested = ?, bill_owner_id = ?,"
            " billed_cents = ?, billing_status = ?, updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (
                clean_findings,
                cost,
                done_at,
                due,
                interval_days,
                1 if bill else 0,
                owner,
                cost if bill else None,
                "pending_invoice" if bill else "not_billed",
                done_at,
                who,
                row["id"],
            ),
        )
        audit(
            conn,
            who,
            "visit.complete",
            "visit",
            str(row["ref"]),
            {"cost_cents": cost, "bill": bill, "bill_owner_id": owner, "next_due_on": due},
            done_at,
        )
        return visit_view(row_by_ref(conn, "visits", ref, "visit"))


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
