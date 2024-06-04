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
