"""Competition entries (migration 67) and withdrawal refunds.

Entry is accepted only while the competition is ``open`` and
``today <= entries_close_on``. The horse needs a passport expiring
no earlier than ``ends_on`` and vaccination programmes current on
``starts_on`` (at least one active programme, none due before the
start). Class capacity is a hard cap on live (non-withdrawn)
entries, one live entry per horse per class, and the fee snapshot
plus its ``entry_fees`` row are written in the entry transaction.
"""

from __future__ import annotations

import sqlite3

from hoofline.competition_classes import fetch_class
from hoofline.competition_common import (
    ENTRY_STATUSES,
    ENTRY_TRANSITIONS,
    audit,
    check_transition,
    entry_view,
    fetch_ref,
    refund_bp_for,
    refund_cents_for,
)
from hoofline.errors import ConflictError
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_text,
)


def _check_passport(conn: sqlite3.Connection, horse: dict[str, object], ends_on: str) -> None:
    row = conn.execute(
        "SELECT expires_on FROM passports WHERE horse_id = ?", (horse["id"],)
    ).fetchone()
    if row is None:
        raise ConflictError("horse has no passport", detail=str(horse["ref"]))
    if str(row[0]) < ends_on:
        raise ConflictError(
            "passport expires before competition ends",
            detail=f"{row[0]} < {ends_on}",
        )


def _check_vaccination(conn: sqlite3.Connection, horse: dict[str, object], starts_on: str) -> None:
    row = conn.execute(
        "SELECT COUNT(*), MIN(next_due_on) FROM vaccination_programmes"
        " WHERE horse_id = ? AND status = 'active'",
        (horse["id"],),
    ).fetchone()
    if row is None or int(row[0]) == 0:
        raise ConflictError("horse has no active vaccination programme", detail=str(horse["ref"]))
    if str(row[1]) < starts_on:
        raise ConflictError(
            "vaccination not current on competition start",
            detail=f"next due {row[1]} < {starts_on}",
        )


def _check_window(competition: dict[str, object], today: str) -> None:
    if competition["status"] != "open":
        raise ConflictError("competition is not open for entries", detail=str(competition["status"]))
    if today > str(competition["entries_close_on"]):
        raise ConflictError(
            "entries have closed",
            detail=f"today {today} > close {competition['entries_close_on']}",
        )


def _check_capacity(conn: sqlite3.Connection, klass: dict[str, object]) -> None:
    row = conn.execute(
        "SELECT COUNT(*) FROM competition_entries WHERE class_id = ? AND status != 'withdrawn'",
        (klass["id"],),
    ).fetchone()
    live = int(row[0]) if row else 0
    if live >= int(str(klass["max_entries"])):
        raise ConflictError(
            "class is full", detail=f"{live} live entries, cap {klass['max_entries']}"
        )


def _check_not_entered(
    conn: sqlite3.Connection, klass: dict[str, object], horse: dict[str, object]
) -> None:
    row = conn.execute(
        "SELECT ref FROM competition_entries"
        " WHERE class_id = ? AND horse_id = ? AND status != 'withdrawn'",
        (klass["id"], horse["id"]),
    ).fetchone()
    if row is not None:
        raise ConflictError("horse already entered in this class", detail=str(row[0]))


def _check_eligible(
    conn: sqlite3.Connection,
    competition: dict[str, object],
    klass: dict[str, object],
    horse: dict[str, object],
    owner: dict[str, object],
    today: str,
) -> None:
    """Every entry gate in one place, in a stable order."""
    _check_window(competition, today)
    if horse["status"] in ("retired", "deceased"):
        raise ConflictError(f"{horse['status']} horse cannot compete", detail=str(horse["ref"]))
    if owner["status"] == "archived":
        raise ConflictError("archived owner cannot enter", detail=str(owner["ref"]))
    _check_passport(conn, horse, str(competition["ends_on"]))
    _check_vaccination(conn, horse, str(competition["starts_on"]))
    _check_not_entered(conn, klass, horse)
    _check_capacity(conn, klass)


def add_entry(
    store: Store,
    *,
    actor: str,
    competition_ref: str,
    class_code: str,
    horse_ref: str,
    rider_name: str,
    owner_ref: str,
    today: str,
) -> dict[str, object]:
    """Enter a horse/rider; fee snapshot + fee row in one transaction."""
    who = require_actor(actor)
    rider = require_text(rider_name, "rider_name", max_length=120)
    day = parse_iso_date(today, "today")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        competition = fetch_ref(conn, "competition", competition_ref)
        klass = fetch_class(conn, competition, class_code)
        horse = fetch_ref(conn, "horse", horse_ref)
        owner = fetch_ref(conn, "owner", owner_ref)
        _check_eligible(conn, competition, klass, horse, owner, day)
        ref = new_reference("ENT")
        fee = int(str(klass["entry_fee_cents"]))
        cursor = conn.execute(
            "INSERT INTO competition_entries (ref, class_id, horse_id, rider_name, owner_id,"
            " status, fee_cents, entered_on, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 'entered', ?, ?, ?, ?, ?, ?)",
            (ref, klass["id"], horse["id"], rider, owner["id"], fee, day, stamp, who, stamp, who),
        )
        conn.execute(
            "INSERT INTO entry_fees (entry_id, owner_id, amount_cents, status,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 'pending', ?, ?, ?, ?)",
            (cursor.lastrowid, owner["id"], fee, stamp, who, stamp, who),
        )
        audit(conn, who, "competition.entry_add", ref, {"fee_cents": fee}, stamp)
        row = fetch_ref(conn, "entry", ref)
    return entry_view(row)


def entry_competition(
    conn: sqlite3.Connection, entry: dict[str, object]
) -> dict[str, object]:
    """The competition an entry belongs to, via its class."""
    row = conn.execute(
        "SELECT comp.* FROM competitions comp"
        " JOIN competition_classes c ON c.competition_id = comp.id WHERE c.id = ?",
        (entry["class_id"],),
    ).fetchone()
    if row is None:  # foreign keys make this unreachable in practice
        raise ConflictError("entry class has no competition", detail=str(entry["ref"]))
    return dict(row)


def withdraw_entry(
    store: Store, *, actor: str, ref: str, today: str, reason: str | None = None
) -> dict[str, object]:
    """Withdraw an entered entry; refund tier from the yard date."""
    who = require_actor(actor)
    day = parse_iso_date(today, "today")
    clean_reason = optional_text(reason, "reason")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        entry = fetch_ref(conn, "entry", ref)
        check_transition(ENTRY_TRANSITIONS, "entry", str(entry["status"]), "withdrawn")
        competition = entry_competition(conn, entry)
        bp = refund_bp_for(
            today=day,
            entries_close_on=str(competition["entries_close_on"]),
            starts_on=str(competition["starts_on"]),
        )
        refund = refund_cents_for(int(str(entry["fee_cents"])), bp)
        conn.execute(
            "UPDATE competition_entries SET status = 'withdrawn', withdrawn_on = ?,"
            " refund_bp = ?, refund_cents = ?, withdraw_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (day, bp, refund, clean_reason, stamp, who, entry["id"]),
        )
        fee_status = {10000: "refunded", 5000: "partially_refunded"}.get(bp)
        if fee_status is not None:
            conn.execute(
                "UPDATE entry_fees SET refund_bp = ?, refund_cents = ?,"
                " status = CASE WHEN status = 'invoiced' THEN status ELSE ? END,"
                " updated_at = ?, updated_by = ? WHERE entry_id = ?",
                (bp, refund, fee_status, stamp, who, entry["id"]),
            )
        detail = {"refund_bp": bp, "refund_cents": refund}
        audit(conn, who, "competition.entry_withdraw", str(entry["ref"]), detail, stamp)
        row = fetch_ref(conn, "entry", str(entry["ref"]))
    return entry_view(row)


def start_entry(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    """Mark an entered entry started; competition must be running."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        entry = fetch_ref(conn, "entry", ref)
        check_transition(ENTRY_TRANSITIONS, "entry", str(entry["status"]), "started")
        competition = entry_competition(conn, entry)
        if competition["status"] != "running":
            raise ConflictError(
                "competition is not running", detail=str(competition["status"])
            )
        conn.execute(
            "UPDATE competition_entries SET status = 'started',"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (stamp, who, entry["id"]),
        )
        audit(conn, who, "competition.entry_start", str(entry["ref"]), {}, stamp)
        row = fetch_ref(conn, "entry", str(entry["ref"]))
    return entry_view(row)


_ENTRY_SELECT = (
    "SELECT e.*, comp.ref AS competition_ref, c.code AS class_code,"
    " h.ref AS horse_ref, o.ref AS owner_ref FROM competition_entries e"
    " JOIN competition_classes c ON c.id = e.class_id"
    " JOIN competitions comp ON comp.id = c.competition_id"
    " JOIN horses h ON h.id = e.horse_id JOIN owners o ON o.id = e.owner_id"
)
_ENTRY_SORTS = {"entered_on": "e.entered_on", "rider_name": "e.rider_name", "ref": "e.ref"}


def get_entry(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        entry = fetch_ref(conn, "entry", ref)
    rows = store.query(f"{_ENTRY_SELECT} WHERE e.id = ?", (entry["id"],))
    return entry_view(rows[0])


def list_entries(
    store: Store,
    *,
    page: Page,
    sort: str = "entered_on",
    competition_ref: str | None = None,
    class_code: str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """Paged entries; competition/class/status filters, allow-list sort."""
    field, descending = require_sort(sort, tuple(_ENTRY_SORTS))
    clauses: list[str] = []
    params: tuple[object, ...] = ()
    if competition_ref is not None:
        clauses.append("comp.ref = ?")
        params += (require_text(competition_ref, "competition ref", max_length=20),)
    if class_code is not None:
        clauses.append("c.code = ?")
        params += (require_text(class_code, "class code", max_length=31).upper(),)
    if status is not None:
        clauses.append("e.status = ?")
        params += (require_choice(status, "status", ENTRY_STATUSES),)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"{_ENTRY_SELECT}{where} ORDER BY {_ENTRY_SORTS[field]} {direction}, e.id"
        " LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    count = store.query_one(
        "SELECT COUNT(*) AS n FROM competition_entries e"
        " JOIN competition_classes c ON c.id = e.class_id"
        f" JOIN competitions comp ON comp.id = c.competition_id{where}",
        params,
    )
    return page_of([entry_view(r) for r in rows], int(str(count["n"])) if count else 0, page)
