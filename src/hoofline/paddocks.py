"""Paddocks: turnout fields with a hard horse capacity.

State machine: ``open -> resting -> open``, ``open|resting ->
retired`` (terminal). A resting paddock takes no new turnout groups
and no new turnout sessions; existing groups stay recorded.
Retiring is blocked while an active turnout group still points at
the paddock. Capacity is enforced where horses join a group (see
:mod:`hoofline.turnout`), inside ``BEGIN IMMEDIATE``.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.records import Page, new_reference
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int, require_text
from hoofline.yard_common import (
    audit,
    fetch_by_ref,
    fetch_one,
    get_by_id,
    insert_row,
    list_page,
    require_id,
    require_transition,
    touch,
)

PADDOCK_SURFACES = ("grass", "sand", "woodchip", "all_weather")
PADDOCK_STATUSES = ("open", "resting", "retired")
PADDOCK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("resting", "retired"),
    "resting": ("open", "retired"),
    "retired": (),
}
MIN_AREA_M2, MAX_AREA_M2 = 100, 1_000_000
MIN_CAPACITY, MAX_CAPACITY = 1, 100


def add_paddock(
    store: Store,
    *,
    actor: str,
    name: str,
    area_m2: int,
    capacity_horses: int,
    surface: str,
) -> dict[str, object]:
    """Create an open paddock; the name must be unique yard-wide."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    area = require_int(area_m2, "area_m2", minimum=MIN_AREA_M2, maximum=MAX_AREA_M2)
    capacity = require_int(
        capacity_horses, "capacity_horses", minimum=MIN_CAPACITY, maximum=MAX_CAPACITY
    )
    clean_surface = require_choice(surface, "surface", PADDOCK_SURFACES)
    ref = new_reference("PAD")
    with store.transaction() as conn:
        clash = conn.execute("SELECT id FROM paddocks WHERE name = ?", (clean_name,)).fetchone()
        if clash is not None:
            raise ConflictError("paddock already exists", detail=clean_name)
        values: dict[str, object] = {
            "ref": ref,
            "name": clean_name,
            "area_m2": area,
            "capacity_horses": capacity,
            "surface": clean_surface,
            "status": "open",
        }
        try:
            paddock_id = insert_row(conn, "paddocks", values, who)
        except sqlite3.IntegrityError as exc:
            raise ConflictError("paddock reference or name clash", detail=str(exc)) from None
        audit(conn, who, "paddock.add", "paddock", paddock_id, {"ref": ref})
        return fetch_one(conn, "paddocks", paddock_id, "paddock")


def get_paddock(store: Store, paddock_id: int) -> dict[str, object]:
    """Fetch one paddock by id."""
    return get_by_id(store, "paddocks", require_id(paddock_id, "paddock_id"), "paddock")


def get_paddock_by_ref(store: Store, ref: str) -> dict[str, object]:
    """Fetch one paddock by its ``PAD-`` reference."""
    return fetch_by_ref(store, "paddocks", require_text(ref, "ref", max_length=20), "paddock")


def list_paddocks(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    status: str | None = None,
    surface: str | None = None,
) -> dict[str, object]:
    """List paddocks with active group and member counts."""
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", PADDOCK_STATUSES))
    if surface is not None:
        clauses.append("surface = ?")
        params.append(require_choice(surface, "surface", PADDOCK_SURFACES))
    columns = (
        "*, (SELECT COUNT(*) FROM turnout_groups WHERE paddock_id = paddocks.id"
        " AND status = 'active') AS active_groups,"
        " (SELECT COUNT(*) FROM turnout_group_members m"
        " JOIN turnout_groups g ON g.id = m.group_id"
        " WHERE g.paddock_id = paddocks.id AND g.status = 'active') AS member_horses"
    )
    return list_page(
        store,
        "paddocks",
        page=page,
        sort=sort,
        where=" AND ".join(clauses),
        params=tuple(params),
        columns=columns,
    )


def set_paddock_status(
    store: Store, *, actor: str, paddock_id: int, target: str
) -> dict[str, object]:
    """Rest, reopen, or retire a paddock (see module state machine).

    Retirement is blocked while an active turnout group uses the
    paddock; archive the group first. Resting keeps groups recorded
    but blocks new groups and sessions.
    """
    who = require_actor(actor)
    clean_target = require_choice(target, "status", PADDOCK_STATUSES)
    with store.transaction() as conn:
        paddock = fetch_one(conn, "paddocks", require_id(paddock_id, "paddock_id"), "paddock")
        require_transition("paddock", str(paddock["status"]), clean_target, PADDOCK_TRANSITIONS)
        if clean_target == "retired":
            blocker = conn.execute(
                "SELECT id FROM turnout_groups WHERE paddock_id = ? AND status = 'active' LIMIT 1",
                (paddock["id"],),
            ).fetchone()
            if blocker is not None:
                raise ConflictError(
                    "paddock has an active turnout group", detail=f"group {blocker[0]}"
                )
        conn.execute("UPDATE paddocks SET status = ? WHERE id = ?", (clean_target, paddock["id"]))
        touch(conn, "paddocks", int(str(paddock["id"])), who)
        audit(
            conn,
            who,
            f"paddock.{clean_target}",
            "paddock",
            int(str(paddock["id"])),
            {"from": paddock["status"], "to": clean_target},
        )
        return fetch_one(conn, "paddocks", int(str(paddock["id"])), "paddock")
