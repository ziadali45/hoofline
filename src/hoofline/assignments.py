"""Horse-to-box assignments: half-open ranges, overlap both ways.

Assignments are ``[from_date, to_date)`` with ``to_date`` null
meaning open-ended; touching ranges do not conflict. One horse per
box and one box per horse are checked inside ``BEGIN IMMEDIATE``.
Isolation boxes require the caller to assert the horse's isolation
flag (``horse_id`` is a plain integer; see
:mod:`hoofline.yard_common`). Assignment state: ``active -> ended``.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_choice
from hoofline.yard_common import (
    audit,
    fetch_one,
    insert_row,
    list_page,
    require_horse_id,
    require_id,
    require_transition,
    touch,
)

ASSIGNMENT_STATUSES = ("active", "ended")


def _overlap(
    conn: sqlite3.Connection,
    column: str,
    value: int,
    from_date: str,
    to_date: str | None,
    *,
    exclude_id: int | None = None,
) -> int | None:
    """Id of an assignment overlapping ``[from_date, to_date)``.

    Half-open: an existing range ending exactly at ``from_date`` (or
    starting exactly at ``to_date``) does not conflict. ``column`` is
    an internal constant (``box_id`` or ``horse_id``).
    """
    row = conn.execute(
        f"SELECT id FROM box_assignments WHERE {column} = ?"
        " AND (? IS NULL OR from_date < ?)"
        " AND (to_date IS NULL OR ? < to_date)"
        " AND (? IS NULL OR id != ?) LIMIT 1",
        (value, to_date, to_date, from_date, exclude_id, exclude_id),
    ).fetchone()
    return int(row[0]) if row is not None else None


def _check_dates(from_date: str, to_date: str | None) -> tuple[str, str | None]:
    start = parse_iso_date(from_date, "from_date")
    end = parse_iso_date(to_date, "to_date") if to_date is not None else None
    if end is not None and end <= start:
        raise ValidationError("to_date must be after from_date", detail=f"{start}..{end}")
    return start, end


def assign_box(
    store: Store,
    *,
    actor: str,
    box_id: int,
    horse_id: int,
    from_date: str,
    to_date: str | None = None,
    horse_isolation: bool = False,
) -> dict[str, object]:
    """Assign one horse to one box for ``[from_date, to_date)``.

    The box must be available; an isolation box requires
    ``horse_isolation=True``. Overlap checks run inside
    ``BEGIN IMMEDIATE`` so concurrent assigns cannot race.
    """
    who = require_actor(actor)
    horse = require_horse_id(horse_id)
    start, end = _check_dates(from_date, to_date)
    if not isinstance(horse_isolation, bool):
        raise ValidationError("horse_isolation must be a boolean")
    with store.transaction() as conn:
        box = fetch_one(conn, "boxes", require_id(box_id, "box_id"), "box")
        if box["status"] != "available":
            raise ConflictError(
                f"box is {box['status']} and cannot be assigned", detail=str(box["ref"])
            )
        if box["kind"] == "isolation" and not horse_isolation:
            raise ConflictError(
                "isolation box requires an isolation-flagged horse", detail=str(box["ref"])
            )
        for column, value, label in (
            ("box_id", int(str(box["id"])), "box"),
            ("horse_id", horse, "horse"),
        ):
            clash = _overlap(conn, column, value, start, end)
            if clash is not None:
                raise ConflictError(
                    f"{label} already assigned in that period",
                    detail=f"assignment {clash}",
                )
        assignment_id = insert_row(
            conn,
            "box_assignments",
            {
                "box_id": box["id"],
                "horse_id": horse,
                "from_date": start,
                "to_date": end,
                "horse_isolation": int(horse_isolation),
                "status": "active",
            },
            who,
        )
        detail = {"box_id": box["id"], "horse_id": horse, "from_date": start, "to_date": end}
        audit(conn, who, "box.assign", "box_assignment", assignment_id, detail)
        return fetch_one(conn, "box_assignments", assignment_id, "assignment")


def unassign_box(
    store: Store, *, actor: str, assignment_id: int, to_date: str
) -> dict[str, object]:
    """End an active assignment at ``to_date`` (exclusive).

    Ending later than a planned ``to_date`` is allowed only when the
    extended range still overlaps nothing for box or horse.
    """
    who = require_actor(actor)
    end = parse_iso_date(to_date, "to_date")
    with store.transaction() as conn:
        row = fetch_one(
            conn, "box_assignments", require_id(assignment_id, "assignment_id"), "assignment"
        )
        require_transition(
            "assignment", str(row["status"]), "ended", {"active": ("ended",), "ended": ()}
        )
        if end <= str(row["from_date"]):
            raise ValidationError(
                "to_date must be after from_date", detail=f"{row['from_date']}..{end}"
            )
        for column in ("box_id", "horse_id"):
            clash = _overlap(
                conn,
                column,
                int(str(row[column])),
                str(row["from_date"]),
                end,
                exclude_id=int(str(row["id"])),
            )
            if clash is not None:
                raise ConflictError(
                    "ending then would overlap another assignment",
                    detail=f"assignment {clash}",
                )
        conn.execute(
            "UPDATE box_assignments SET to_date = ?, status = 'ended' WHERE id = ?",
            (end, row["id"]),
        )
        touch(conn, "box_assignments", int(str(row["id"])), who)
        audit(conn, who, "box.unassign", "box_assignment", int(str(row["id"])), {"to_date": end})
        return fetch_one(conn, "box_assignments", int(str(row["id"])), "assignment")


def list_assignments(
    store: Store,
    *,
    page: Page,
    sort: str = "from_date",
    box_id: int | None = None,
    horse_id: int | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """List assignments, optionally filtered by box, horse, status."""
    clauses: list[str] = []
    params: list[object] = []
    if box_id is not None:
        clauses.append("box_id = ?")
        params.append(require_id(box_id, "box_id"))
    if horse_id is not None:
        clauses.append("horse_id = ?")
        params.append(require_horse_id(horse_id))
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", ASSIGNMENT_STATUSES))
    return list_page(
        store,
        "box_assignments",
        page=page,
        sort=sort,
        where=" AND ".join(clauses),
        params=tuple(params),
    )
