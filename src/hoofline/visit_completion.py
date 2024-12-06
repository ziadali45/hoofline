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
    owner = require_int(bill_owner_id, "bill_owner_id", minimum=1) if bill else None
    clean_interval = _interval_days(interval) if interval is not None else None
    completed_date = datetime.fromisoformat(
        completed_at.replace("Z", "+00:00")
    ).date()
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
