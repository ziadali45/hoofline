"""Travelling hire boxes (migration 62).

A hire box is a portable stall unit rented by the day and attached
to a transport booking; its capacity adds to the vehicle's for that
journey and its ``daily_cents`` snapshots onto the booking-box row
at attach time. Status is ``available``, ``maintenance``, or
``retired`` (terminal); only available boxes attach to new
bookings, and a box with live bookings cannot leave ``available``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.lesson_common import paged, total
from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.transport_common import HIRE_BOX_STATUSES, HIRE_BOX_TRANSITIONS
from hoofline.transport_common import MAX_HIRE_BOX_CAPACITY, audit, check_transition
from hoofline.transport_common import fetch_ref, hire_box_view
from hoofline.validation import require_actor, require_choice, require_int
from hoofline.validation import require_money_cents, require_text


def add_hire_box(
    store: Store, *, actor: str, name: str, capacity_horses: int, daily_cents: int
) -> dict[str, object]:
    """Create an available hire box with a fresh ``HBX-`` reference."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    capacity = require_int(capacity_horses, "capacity_horses",
                           minimum=1, maximum=MAX_HIRE_BOX_CAPACITY)
    daily = require_money_cents(daily_cents, "daily_cents")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        clash = conn.execute(
            "SELECT ref FROM hire_boxes WHERE name = ?", (clean_name,)
        ).fetchone()
        if clash is not None:
            raise ConflictError("hire box name already used", detail=str(clash[0]))
        ref = new_reference("HBX")
