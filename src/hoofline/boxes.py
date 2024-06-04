"""Boxes (stables) and horse-to-box assignments.

Stored box status is ``available | maintenance | retired``;
``occupied`` is derived from an assignment covering a given date, so
future and past assignments never corrupt the stored state. The
design state machine reads: available -> occupied (derived) ->
available, available -> maintenance -> available, available ->
retired (terminal). Assignments are half-open ``[from_date, to_date)``
with ``to_date`` null meaning open-ended; touching ranges do not
conflict. Overlap is checked for both the box and the horse inside
one ``BEGIN IMMEDIATE`` transaction. ``horse_id`` is a plain integer
(see :mod:`hoofline.yard_common`); isolation boxes require the caller
to assert the horse's isolation flag explicitly.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, new_reference
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)
from hoofline.yard_common import (
    audit,
    fetch_by_ref,
    fetch_one,
    get_by_id,
    list_page,
    meta_values,
    require_horse_id,
    require_id,
    require_transition,
    touch,
)

BOX_KINDS = ("standard", "foaling", "isolation")
BOX_STATUSES = ("available", "maintenance", "retired")
BOX_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "available": ("maintenance", "retired"),
    "maintenance": ("available",),
    "retired": (),
}
MIN_SIZE_X10, MAX_SIZE_X10 = 50, 1000


def add_box(
    store: Store,
    *,
    actor: str,
    barn: str,
    name: str,
    size_m2_x10: int,
    kind: str,
) -> dict[str, object]:
    """Create an available box; barn+name must be unique."""
    who = require_actor(actor)
    clean_barn = require_text(barn, "barn", max_length=120)
    clean_name = require_text(name, "name", max_length=120)
    size = require_int(size_m2_x10, "size_m2_x10", minimum=MIN_SIZE_X10, maximum=MAX_SIZE_X10)
    clean_kind = require_choice(kind, "kind", BOX_KINDS)
    ref = new_reference("BOX")
    with store.transaction() as conn:
        clash = conn.execute(
            "SELECT id FROM boxes WHERE barn = ? AND name = ?", (clean_barn, clean_name)
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                "box already exists in barn", detail=f"{clean_barn}/{clean_name}"
            )
        try:
            cursor = conn.execute(
                "INSERT INTO boxes (ref, barn, name, size_m2_x10, kind, status,"
                " created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, 'available', ?, ?, ?, ?)",
                (ref, clean_barn, clean_name, size, clean_kind, *meta_values(who)),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("box reference or name clash", detail=str(exc)) from None
        box_id = int(cursor.lastrowid or 0)
        audit(conn, who, "box.add", "box", box_id, {"ref": ref, "kind": clean_kind})
        return fetch_one(conn, "boxes", box_id, "box")


def get_box(store: Store, box_id: int) -> dict[str, object]:
    """Fetch one box by id."""
    return get_by_id(store, "boxes", require_id(box_id, "box_id"), "box")


def get_box_by_ref(store: Store, ref: str) -> dict[str, object]:
    """Fetch one box by its ``BOX-`` reference."""
    return fetch_by_ref(store, "boxes", require_text(ref, "ref", max_length=20), "box")


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def list_boxes(
    store: Store,
    *,
    page: Page,
    sort: str = "barn",
    status: str | None = None,
    barn: str | None = None,
    kind: str | None = None,
    on_date: str | None = None,
) -> dict[str, object]:
    """List boxes with the horse occupying each on ``on_date``.

    ``on_date`` defaults to today (UTC); ``occupied_horse_id`` is
    null when no assignment covers that date.
    """
    day = parse_iso_date(on_date, "on_date") if on_date is not None else _today()
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", BOX_STATUSES))
    if barn is not None:
        clauses.append("barn = ?")
        params.append(require_text(barn, "barn", max_length=120))
    if kind is not None:
        clauses.append("kind = ?")
        params.append(require_choice(kind, "kind", BOX_KINDS))
    columns = (
        "*, (SELECT horse_id FROM box_assignments WHERE box_id = boxes.id"
        " AND from_date <= ? AND (to_date IS NULL OR ? < to_date)"
        " ORDER BY from_date DESC LIMIT 1) AS occupied_horse_id"
    )
    return list_page(
        store,
        "boxes",
        page=page,
        sort=sort,
        where=" AND ".join(clauses),
        params=tuple(params),
        columns=columns,
        column_params=(day, day),
    )


def set_box_status(
    store: Store,
    *,
    actor: str,
    box_id: int,
    target: str,
    on_date: str | None = None,
) -> dict[str, object]:
    """Move a box to maintenance/available/retired.

    Maintenance and retirement are blocked while an assignment
    covers today or the future (``on_date`` overrides today in
    tests); the horse must be unassigned first.
    """
    who = require_actor(actor)
    clean_target = require_choice(target, "status", BOX_STATUSES)
    day = parse_iso_date(on_date, "on_date") if on_date is not None else _today()
    with store.transaction() as conn:
        box = fetch_one(conn, "boxes", require_id(box_id, "box_id"), "box")
        require_transition("box", str(box["status"]), clean_target, BOX_TRANSITIONS)
        if clean_target in ("maintenance", "retired"):
            blocker = conn.execute(
                "SELECT id FROM box_assignments WHERE box_id = ?"
                " AND (to_date IS NULL OR to_date > ?) LIMIT 1",
                (box["id"], day),
            ).fetchone()
            if blocker is not None:
                raise ConflictError(
                    "box has a current or future assignment",
                    detail=f"assignment {blocker[0]}",
                )
        conn.execute(
            "UPDATE boxes SET status = ? WHERE id = ?", (clean_target, box["id"])
        )
        touch(conn, "boxes", int(str(box["id"])), who)
        audit(
            conn, who, f"box.{clean_target}", "box", int(str(box["id"])),
            {"from": box["status"], "to": clean_target},
        )
        return fetch_one(conn, "boxes", int(str(box["id"])), "box")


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
    ``horse_isolation=True`` (the caller asserts the horse flag
    until the horses domain lands). Capacity/overlap checks run
    inside ``BEGIN IMMEDIATE`` so concurrent assigns cannot race.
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
        cursor = conn.execute(
            "INSERT INTO box_assignments (box_id, horse_id, from_date, to_date,"
            " horse_isolation, status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (box["id"], horse, start, end, int(horse_isolation), *meta_values(who)),
        )
        assignment_id = int(cursor.lastrowid or 0)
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
                conn, column, int(str(row[column])), str(row["from_date"]), end,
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
        params.append(require_choice(status, "status", ("active", "ended")))
    return list_page(
        store, "box_assignments", page=page, sort=sort,
        where=" AND ".join(clauses), params=tuple(params),
    )
