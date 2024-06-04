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
        "SELECT horse_id FROM turnout_group_members WHERE group_id = ?"
        " ORDER BY horse_id",
        (group_id,),
    ).fetchall()
    return [int(row[0]) for row in rows]


def create_group(
    store: Store, *, actor: str, name: str, paddock_id: int
) -> dict[str, object]:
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
            conn, "turnout_groups",
            {"name": clean_name, "paddock_id": paddock["id"], "status": "active"}, who,
        )
        audit(conn, who, "turnout.group_create", "turnout_group", group_id,
              {"paddock_id": paddock["id"]})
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
