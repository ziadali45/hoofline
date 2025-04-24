"""Arena booking list, timetable, metrics, and health invariants.

The timetable merges live bookings, active blocks, and linked
lessons overlapping one UTC date, ordered by start. Metrics count
overlapping live use and hard-capacity violations as invariants:
either one makes the arena health check an error, and holds past
their 48h expiry awaiting a sweep make it a warning.
"""

from __future__ import annotations

from datetime import date, timedelta

from hoofline.arena_bookings import BOOKING_FROM, BOOKING_SELECT, booking_view
from hoofline.arena_common import (
    BOOKING_PURPOSES,
    BOOKING_STATUSES,
    fetch_ref,
    paged,
    stamp,
    total,
)
from hoofline.records import Page, page_of, require_sort
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_choice, require_text

_SORTS = {"starts_at": "b.starts_at", "status": "b.status", "fee_cents": "b.fee_cents"}


def list_bookings(
    store: Store,
    *,
    page: Page,
    sort: str = "starts_at",
    arena_ref: str | None = None,
    owner_ref: str | None = None,
    status: str | None = None,
    purpose: str | None = None,
) -> dict[str, object]:
    """Paged bookings; optional arena/owner/status/purpose filters."""
    clauses: list[str] = []
    params: list[object] = []
    if arena_ref is not None:
        clauses.append("a.ref = ?")
        params.append(require_text(arena_ref, "arena ref", max_length=20))
    if owner_ref is not None:
        clauses.append("o.ref = ?")
        params.append(require_text(owner_ref, "owner ref", max_length=20))
    if status is not None:
        clauses.append("b.status = ?")
        params.append(require_choice(status, "status", BOOKING_STATUSES))
    if purpose is not None:
        clauses.append("b.purpose = ?")
        params.append(require_choice(purpose, "purpose", BOOKING_PURPOSES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    from_where = f"{BOOKING_FROM}{where}"
    rows = paged(
        store,
        select=BOOKING_SELECT,
        from_where=from_where,
        params=tuple(params),
        order="b.id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    return page_of([booking_view(r) for r in rows], total(store, from_where, tuple(params)), page)
