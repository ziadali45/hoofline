"""Competitions and classes (migrations 65-66).

A competition moves ``draft -> open -> closed -> running ->
finished`` (``draft|open -> cancelled``). Classes belong to one
competition, carry the entry fee in USD cents and a hard capacity,
and may be added or repriced only while the competition is draft
or open; entered fees are snapshots and never follow repricing.
Entries live in :mod:`hoofline.competition_entries`.
"""

from __future__ import annotations

from hoofline.competition_common import (
    COMPETITION_STATUSES,
    audit,
    competition_view,
    fetch_ref,
    paged,
    validate_dates,
)
from hoofline.records import Page, new_reference, utc_now_iso
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_choice, require_text


def create_competition(
    store: Store,
    *,
    actor: str,
    name: str,
    venue: str,
    starts_on: str,
    ends_on: str,
    entries_close_on: str,
    notes: str | None = None,
) -> dict[str, object]:
    """Create a draft competition with a fresh ``CMP-`` reference."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    clean_venue = require_text(venue, "venue", max_length=120)
    starts, ends, close = validate_dates(starts_on, ends_on, entries_close_on)
    clean_notes = optional_text(notes, "notes")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        ref = new_reference("CMP")
        conn.execute(
            "INSERT INTO competitions (ref, name, venue, starts_on, ends_on,"
            " entries_close_on, status, notes, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?)",
            (ref, clean_name, clean_venue, starts, ends, close, clean_notes, stamp, who, stamp, who),
        )
        audit(conn, who, "competition.create", ref, {"name": clean_name}, stamp)
        row = fetch_ref(conn, "competition", ref)
    return competition_view(row)


def get_competition(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return competition_view(fetch_ref(conn, "competition", ref))


_SORTS = {
    "starts_on": "starts_on",
    "ends_on": "ends_on",
    "entries_close_on": "entries_close_on",
    "name": "name",
    "venue": "venue",
    "ref": "ref",
}


def list_competitions(
    store: Store,
    *,
    page: Page,
    sort: str = "starts_on",
    status: str | None = None,
    venue: str | None = None,
) -> dict[str, object]:
    """Paged competitions; exact status/venue filters, allow-list sort."""
    filters: list[tuple[str, object]] = []
    if status is not None:
        filters.append(("status", require_choice(status, "status", COMPETITION_STATUSES)))
    if venue is not None:
        filters.append(("venue", require_text(venue, "venue", max_length=120)))
    return paged(
        store,
        table="competitions",
        filters=filters,
        sort=sort,
        columns=_SORTS,
        page=page,
        view=competition_view,
    )
