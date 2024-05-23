"""Turnout groups: named horse groups bound to one paddock.

A group is created only on an ``open`` paddock (resting/retired
paddocks take no new groups). Group size never exceeds the
paddock's ``capacity_horses``: the count and the insert run in one
``BEGIN IMMEDIATE`` transaction. A horse may belong to several
groups; simultaneous turnout is prevented at session level (see
:mod:`hoofline.turnout_sessions`). ``horse_id`` is a plain integer
(see :mod:`hoofline.yard_common`). Groups move ``active ->
archived`` (terminal) and keep their membership history.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_text
from hoofline.yard_common import (
    audit,
    fetch_one,
    get_by_id,
    insert_row,
    list_page,
    require_horse_id,
    require_id,
    require_transition,
    touch,
)

GROUP_STATUSES = ("active", "archived")
GROUP_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("archived",), "archived": ()}


def _members(conn: sqlite3.Connection, group_id: int) -> list[int]:
    rows = conn.execute(
        "SELECT horse_id FROM turnout_group_members WHERE group_id = ? ORDER BY horse_id",
        (group_id,),
    ).fetchall()
    return [int(row[0]) for row in rows]


def create_group(store: Store, *, actor: str, name: str, paddock_id: int) -> dict[str, object]:
    """Create an empty active group on an open paddock."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    with store.transaction() as conn:
        paddock = fetch_one(conn, "paddocks", require_id(paddock_id, "paddock_id"), "paddock")
        if paddock["status"] != "open":
            raise ConflictError(
                f"paddock is {paddock['status']} and takes no new groups",
                detail=str(paddock["ref"]),
            )
        clash = conn.execute(
            "SELECT id FROM turnout_groups WHERE name = ?", (clean_name,)
        ).fetchone()
        if clash is not None:
            raise ConflictError("turnout group already exists", detail=clean_name)
        group_id = insert_row(
            conn,
            "turnout_groups",
            {"name": clean_name, "paddock_id": paddock["id"], "status": "active"},
            who,
        )
        audit(
            conn,
            who,
            "turnout.group_create",
            "turnout_group",
            group_id,
            {"paddock_id": paddock["id"]},
        )
        group = fetch_one(conn, "turnout_groups", group_id, "group")
        group["horse_ids"] = []
        return group


def get_group(store: Store, group_id: int) -> dict[str, object]:
    """Fetch one group with its sorted member horse ids."""
    group = get_by_id(store, "turnout_groups", require_id(group_id, "group_id"), "group")
    rows = store.query(
        "SELECT horse_id FROM turnout_group_members WHERE group_id = ? ORDER BY horse_id",
        (group["id"],),
    )
    group["horse_ids"] = [int(str(row["horse_id"])) for row in rows]
    return group


def _active_group(conn: sqlite3.Connection, group_id: int) -> dict[str, object]:
    group = fetch_one(conn, "turnout_groups", require_id(group_id, "group_id"), "group")
    if group["status"] != "active":
        raise ConflictError("turnout group is archived", detail=str(group["name"]))
    return group


def add_horse(store: Store, *, actor: str, group_id: int, horse_id: int) -> dict[str, object]:
    """Add one horse to a group, enforcing paddock capacity.

    The member count, duplicate check, and insert share one
    ``BEGIN IMMEDIATE`` transaction, so capacity cannot be raced.
    """
    who = require_actor(actor)
    horse = require_horse_id(horse_id)
    with store.transaction() as conn:
        group = _active_group(conn, group_id)
        paddock = fetch_one(conn, "paddocks", int(str(group["paddock_id"])), "paddock")
        members = _members(conn, int(str(group["id"])))
        if horse in members:
            raise ConflictError("horse already in group", detail=str(horse))
        capacity = int(str(paddock["capacity_horses"]))
        if len(members) >= capacity:
            raise ConflictError(
                "paddock capacity reached",
                detail=f"{len(members)}/{capacity} horses",
            )
        conn.execute(
            "INSERT INTO turnout_group_members (group_id, horse_id, added_at, added_by)"
            " VALUES (?, ?, ?, ?)",
            (group["id"], horse, utc_now_iso(), who),
        )
        touch(conn, "turnout_groups", int(str(group["id"])), who)
        audit(
            conn,
            who,
            "turnout.add_horse",
            "turnout_group",
            int(str(group["id"])),
            {"horse_id": horse},
        )
        group["horse_ids"] = sorted([*members, horse])
        return group


def remove_horse(store: Store, *, actor: str, group_id: int, horse_id: int) -> dict[str, object]:
    """Remove one horse from an active group."""
    who = require_actor(actor)
    horse = require_horse_id(horse_id)
    with store.transaction() as conn:
        group = _active_group(conn, group_id)
        cursor = conn.execute(
            "DELETE FROM turnout_group_members WHERE group_id = ? AND horse_id = ?",
            (group["id"], horse),
        )
        if cursor.rowcount == 0:
            raise NotFoundError("horse is not in group", detail=str(horse))
        touch(conn, "turnout_groups", int(str(group["id"])), who)
        audit(
            conn,
            who,
            "turnout.remove_horse",
            "turnout_group",
            int(str(group["id"])),
            {"horse_id": horse},
        )
        group["horse_ids"] = _members(conn, int(str(group["id"])))
        return group


def archive_group(store: Store, *, actor: str, group_id: int) -> dict[str, object]:
    """Archive a group; blocked while a session is still out."""
    who = require_actor(actor)
    with store.transaction() as conn:
        group = fetch_one(conn, "turnout_groups", require_id(group_id, "group_id"), "group")
        require_transition("group", str(group["status"]), "archived", GROUP_TRANSITIONS)
        open_session = conn.execute(
            "SELECT id FROM turnout_sessions WHERE group_id = ? AND status = 'out' LIMIT 1",
            (group["id"],),
        ).fetchone()
        if open_session is not None:
            raise ConflictError(
                "group has a session still out", detail=f"session {open_session[0]}"
            )
        conn.execute("UPDATE turnout_groups SET status = 'archived' WHERE id = ?", (group["id"],))
        touch(conn, "turnout_groups", int(str(group["id"])), who)
        audit(conn, who, "turnout.group_archive", "turnout_group", int(str(group["id"])), {})
        group = fetch_one(conn, "turnout_groups", int(str(group["id"])), "group")
        group["horse_ids"] = _members(conn, int(str(group["id"])))
        return group


def list_groups(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    paddock_id: int | None = None,
    status: str | None = None,
) -> dict[str, object]:
    """List groups with member counts, optionally filtered."""
    clauses: list[str] = []
    params: list[object] = []
    if paddock_id is not None:
        clauses.append("paddock_id = ?")
        params.append(require_id(paddock_id, "paddock_id"))
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", GROUP_STATUSES))
    columns = (
        "*, (SELECT COUNT(*) FROM turnout_group_members"
        " WHERE group_id = turnout_groups.id) AS member_count"
    )
    return list_page(
        store,
        "turnout_groups",
        page=page,
        sort=sort,
        where=" AND ".join(clauses),
        params=tuple(params),
        columns=columns,
    )
