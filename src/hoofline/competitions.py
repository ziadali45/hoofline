"""Competitions and classes (migrations 65-66).

A competition moves ``draft -> open -> closed -> running ->
finished`` (``draft|open -> cancelled``). Classes belong to one
competition, carry the entry fee in USD cents and a hard capacity,
and may be added or repriced only while the competition is draft
or open; entered fees are snapshots and never follow repricing.
Entries live in :mod:`hoofline.competition_entries`.
"""

from __future__ import annotations

import sqlite3

from hoofline.competition_common import (
    COMPETITION_STATUSES,
    COMPETITION_TRANSITIONS,
    audit,
    check_transition,
    competition_view,
    fetch_ref,
    paged,
    validate_dates,
)
from hoofline.errors import ConflictError
from hoofline.records import Page, new_reference, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_text,
)


def _clean_fields(
    name: str, venue: str, starts_on: str, ends_on: str, close_on: str, notes: str | None
) -> tuple[str, str, str, str, str, str | None]:
    """The one validation path shared by create and draft update."""
    starts, ends, close = validate_dates(starts_on, ends_on, close_on)
    return (
        require_text(name, "name", max_length=120),
        require_text(venue, "venue", max_length=120),
        starts,
        ends,
        close,
        optional_text(notes, "notes"),
    )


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
    fields = _clean_fields(name, venue, starts_on, ends_on, entries_close_on, notes)
    clean_name, clean_venue, starts, ends, close, clean_notes = fields
    stamp = utc_now_iso()
    with store.transaction() as conn:
        ref = new_reference("CMP")
        conn.execute(
            "INSERT INTO competitions (ref, name, venue, starts_on, ends_on,"
            " entries_close_on, status, notes, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?)",
            (
                ref,
                clean_name,
                clean_venue,
                starts,
                ends,
                close,
                clean_notes,
                stamp,
                who,
                stamp,
                who,
            ),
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


def update_competition(
    store: Store,
    *,
    actor: str,
    ref: str,
    name: str,
    venue: str,
    starts_on: str,
    ends_on: str,
    entries_close_on: str,
    notes: str | None = None,
) -> dict[str, object]:
    """Replace draft fields; once open, dates and venue are frozen
    because entries were accepted against them."""
    who = require_actor(actor)
    fields = _clean_fields(name, venue, starts_on, ends_on, entries_close_on, notes)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "competition", ref)
        if row["status"] != "draft":
            raise ConflictError(
                "only a draft competition can be updated", detail=str(row["status"])
            )
        conn.execute(
            "UPDATE competitions SET name = ?, venue = ?, starts_on = ?, ends_on = ?,"
            " entries_close_on = ?, notes = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (*fields, stamp, who, row["id"]),
        )
        audit(conn, who, "competition.update", str(row["ref"]), {"name": fields[0]}, stamp)
        updated = fetch_ref(conn, "competition", str(row["ref"]))
    return competition_view(updated)


def _count(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> int:
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


def transition_competition(
    store: Store, *, actor: str, ref: str, target: str, today: str | None = None
) -> dict[str, object]:
    """State machine move: open needs a class, running needs today
    in [starts_on, ends_on], finished needs terminal entries.
    Cancellation is separate because it refunds entry fees."""
    who = require_actor(actor)
    goal = require_choice(target, "target", COMPETITION_STATUSES)
    day = parse_iso_date(today, "today") if today is not None else None
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "competition", ref)
        check_transition(COMPETITION_TRANSITIONS, "competition", str(row["status"]), goal)
        if goal == "open" and not _count(
            conn, "SELECT COUNT(*) FROM competition_classes WHERE competition_id = ?", (row["id"],)
        ):
            raise ConflictError("competition has no classes to open", detail=str(row["ref"]))
        if goal == "running" and (
            day is None or not str(row["starts_on"]) <= day <= str(row["ends_on"])
        ):
            raise ConflictError(
                "competition can only run between starts_on and ends_on",
                detail=f"today={day} starts_on={row['starts_on']} ends_on={row['ends_on']}",
            )
        if goal == "finished" and _count(
            conn,
            "SELECT COUNT(*) FROM competition_entries e"
            " JOIN competition_classes c ON c.id = e.class_id"
            " WHERE c.competition_id = ? AND e.status IN ('entered', 'started')",
            (row["id"],),
        ):
            raise ConflictError("entries still await an outcome", detail=str(row["ref"]))
        conn.execute(
            "UPDATE competitions SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (goal, stamp, who, row["id"]),
        )
        audit(conn, who, f"competition.{goal}", str(row["ref"]), {"today": day}, stamp)
        updated = fetch_ref(conn, "competition", str(row["ref"]))
    return competition_view(updated)


def cancel_competition(
    store: Store, *, actor: str, ref: str, today: str, reason: str | None = None
) -> dict[str, object]:
    """Cancel a draft/open competition; live entries are withdrawn
    with a 100% fee refund in the same transaction, never deleted."""
    who = require_actor(actor)
    day = parse_iso_date(today, "today")
    clean_reason = optional_text(reason, "reason")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "competition", ref)
        check_transition(COMPETITION_TRANSITIONS, "competition", str(row["status"]), "cancelled")
        live = conn.execute(
            "SELECT e.id, e.fee_cents FROM competition_entries e"
            " JOIN competition_classes c ON c.id = e.class_id"
            " WHERE c.competition_id = ? AND e.status = 'entered'",
            (row["id"],),
        ).fetchall()
        for entry_id, fee_cents in live:
            conn.execute(
                "UPDATE competition_entries SET status = 'withdrawn', withdrawn_on = ?,"
                " refund_bp = 10000, refund_cents = ?, withdraw_reason = ?,"
                " updated_at = ?, updated_by = ? WHERE id = ?",
                (day, fee_cents, clean_reason, stamp, who, entry_id),
            )
            conn.execute(
                "UPDATE entry_fees SET refund_bp = 10000, refund_cents = amount_cents,"
                " status = 'refunded', updated_at = ?, updated_by = ? WHERE entry_id = ?",
                (stamp, who, entry_id),
            )
        conn.execute(
            "UPDATE competitions SET status = 'cancelled', updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (stamp, who, row["id"]),
        )
        detail: dict[str, object] = {"today": day, "entries_refunded": len(live)}
        audit(conn, who, "competition.cancelled", str(row["ref"]), detail, stamp)
        updated = fetch_ref(conn, "competition", str(row["ref"]))
    view = competition_view(updated)
    view["entries_refunded"] = len(live)
    return view
