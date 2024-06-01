"""Turnout sessions: horses out to a paddock and back in.

A session belongs to one group on one yard date. ``out_at``/``in_at``
are UTC ISO timestamps whose date part must equal the yard date, and
``in_at`` must be after ``out_at`` (same yard date; overnight
turnout is two sessions). Members are snapshotted into
``turnout_session_horses`` at turnout-out, so later membership edits
never rewrite history. A horse cannot be in two overlapping
sessions: intervals are half-open ``[out_at, in_at)`` and an open
session (``in_at`` null) overlaps everything after its ``out_at``.
All checks run inside ``BEGIN IMMEDIATE`` with bound parameters.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
)
from hoofline.yard_common import (
    audit,
    fetch_one,
    get_by_id,
    insert_row,
    list_page,
    require_id,
    require_transition,
    touch,
)

SESSION_STATUSES = ("out", "in")
SESSION_TRANSITIONS: dict[str, tuple[str, ...]] = {"out": ("in",), "in": ()}


def _session_horses(conn: sqlite3.Connection, session_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT horse_id FROM turnout_session_horses WHERE session_id = ? ORDER BY horse_id",
        (session_id,),
    ).fetchall()
    return [int(row[0]) for row in rows]


def _check_moment(yard_date: str, moment: str, field: str) -> tuple[str, str]:
    day = parse_iso_date(yard_date, "yard_date")
    stamp = parse_iso_datetime(moment, field)
    if stamp[:10] != day:
        raise ValidationError(f"{field} must fall on the yard date", detail=f"{stamp} vs {day}")
    return day, stamp


def _horse_clash(conn: sqlite3.Connection, horse_id: int, out_at: str) -> int | None:
    """Session id overlapping a new open session starting ``out_at``."""
    row = conn.execute(
        "SELECT s.id FROM turnout_sessions s"
        " JOIN turnout_session_horses h ON h.session_id = s.id"
        " WHERE h.horse_id = ? AND (s.in_at IS NULL OR ? < s.in_at)"
        " LIMIT 1",
        (horse_id, out_at),
    ).fetchone()
    return int(row[0]) if row is not None else None


def turnout_out(
    store: Store, *, actor: str, group_id: int, yard_date: str, out_at: str
) -> dict[str, object]:
    """Turn a group out: open a session and snapshot its horses.

    Group active and non-empty, paddock open and within capacity,
    no member already out in an overlapping session.
    """
    who = require_actor(actor)
    day, stamp = _check_moment(yard_date, out_at, "out_at")
    with store.transaction() as conn:
        group = fetch_one(conn, "turnout_groups", require_id(group_id, "group_id"), "group")
        if group["status"] != "active":
            raise ConflictError("turnout group is archived", detail=str(group["name"]))
        paddock = fetch_one(conn, "paddocks", int(str(group["paddock_id"])), "paddock")
        if paddock["status"] != "open":
            raise ConflictError(
                f"paddock is {paddock['status']} and takes no turnout",
                detail=str(paddock["ref"]),
            )
        member_rows = conn.execute(
            "SELECT horse_id FROM turnout_group_members WHERE group_id = ? ORDER BY horse_id",
            (group["id"],),
        ).fetchall()
        members = [int(row[0]) for row in member_rows]
        if not members:
            raise ConflictError("turnout group has no horses", detail=str(group["name"]))
        capacity = int(str(paddock["capacity_horses"]))
        if len(members) > capacity:
            raise ConflictError(
                "paddock capacity exceeded", detail=f"{len(members)}/{capacity} horses"
            )
        for horse in members:
            clash = _horse_clash(conn, horse, stamp)
            if clash is not None:
                raise ConflictError(
                    "horse already in an overlapping turnout session",
                    detail=f"horse {horse}, session {clash}",
                )
        session_id = insert_row(
            conn,
            "turnout_sessions",
            {
                "group_id": group["id"],
                "yard_date": day,
                "out_at": stamp,
                "in_at": None,
                "status": "out",
            },
            who,
        )
        for horse in members:
            conn.execute(
                "INSERT INTO turnout_session_horses (session_id, horse_id) VALUES (?, ?)",
                (session_id, horse),
            )
        audit(
            conn,
            who,
            "turnout.out",
            "turnout_session",
            session_id,
            {"group_id": group["id"], "horse_ids": members, "out_at": stamp},
        )
        session = fetch_one(conn, "turnout_sessions", session_id, "session")
        session["horse_ids"] = members
        return session


def turnout_in(store: Store, *, actor: str, session_id: int, in_at: str) -> dict[str, object]:
    """Bring a session in: ``in_at`` after ``out_at``, same yard date."""
    who = require_actor(actor)
    stamp = parse_iso_datetime(in_at, "in_at")
    with store.transaction() as conn:
        session = fetch_one(
            conn, "turnout_sessions", require_id(session_id, "session_id"), "session"
        )
        require_transition("session", str(session["status"]), "in", SESSION_TRANSITIONS)
        if stamp[:10] != str(session["yard_date"]):
            raise ValidationError(
                "in_at must fall on the yard date",
                detail=f"{stamp} vs {session['yard_date']}",
            )
        if stamp <= str(session["out_at"]):
            raise ValidationError(
                "in_at must be after out_at", detail=f"{session['out_at']}..{stamp}"
            )
        conn.execute(
            "UPDATE turnout_sessions SET in_at = ?, status = 'in' WHERE id = ?",
            (stamp, session["id"]),
        )
        touch(conn, "turnout_sessions", int(str(session["id"])), who)
        audit(conn, who, "turnout.in", "turnout_session", int(str(session["id"])), {"in_at": stamp})
        session = fetch_one(conn, "turnout_sessions", int(str(session["id"])), "session")
        session["horse_ids"] = _session_horses(conn, int(str(session["id"])))
        return session


def get_session(store: Store, session_id: int) -> dict[str, object]:
    """Fetch one session with its snapshotted horse ids."""
    session = get_by_id(store, "turnout_sessions", require_id(session_id, "session_id"), "session")
    rows = store.query(
        "SELECT horse_id FROM turnout_session_horses WHERE session_id = ? ORDER BY horse_id",
        (session["id"],),
    )
    session["horse_ids"] = [int(str(row["horse_id"])) for row in rows]
    return session


def list_sessions(
    store: Store,
    *,
    page: Page,
    sort: str = "out_at",
    group_id: int | None = None,
    yard_date: str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """List sessions with horse counts, optionally filtered."""
    clauses: list[str] = []
    params: list[object] = []
    if group_id is not None:
        clauses.append("group_id = ?")
        params.append(require_id(group_id, "group_id"))
    if yard_date is not None:
        clauses.append("yard_date = ?")
        params.append(parse_iso_date(yard_date, "yard_date"))
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", SESSION_STATUSES))
    columns = (
        "*, (SELECT COUNT(*) FROM turnout_session_horses"
        " WHERE session_id = turnout_sessions.id) AS horse_count"
    )
    return list_page(
        store,
        "turnout_sessions",
        page=page,
        sort=sort,
        where=" AND ".join(clauses),
        params=tuple(params),
        columns=columns,
    )
