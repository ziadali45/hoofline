"""Shared helpers for the yard domain (boxes, paddocks, turnout).

``horse_id`` is a plain positive integer throughout this domain: the
horses table is built in a parallel branch (migrations 15-19), so no
foreign key can reference it yet. Callers assert horse facts that the
horses domain will later own (for example the isolation flag); see
``docs/yard.md``. Every mutation runs in ``BEGIN IMMEDIATE`` (via
``Store.transaction``) with bound parameters and an audit entry in
the same transaction.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import require_actor, require_int

# Internal table allow-list: names reach SQL only from this mapping,
# never from caller text. Values are the sort allow-list per table.
TABLE_SORTS: dict[str, tuple[str, ...]] = {
    "boxes": ("id", "ref", "barn", "name", "kind", "status", "created_at"),
    "paddocks": ("id", "ref", "name", "capacity_horses", "status", "created_at"),
    "box_assignments": ("id", "box_id", "horse_id", "from_date", "status"),
    "turnout_groups": ("id", "name", "paddock_id", "status", "created_at"),
    "turnout_sessions": ("id", "group_id", "yard_date", "out_at", "status"),
}


def require_id(value: int, field: str) -> int:
    """A stored record id: a true int, at least 1, never clamped."""
    return require_int(value, field, minimum=1)


def require_horse_id(value: int) -> int:
    """Plain-integer horse reference (see module docstring)."""
    return require_int(value, "horse_id", minimum=1)


def meta_values(actor: str) -> tuple[str, str, str, str]:
    """``created_at/by, updated_at/by`` values for one insert."""
    who = require_actor(actor)
    stamp = utc_now_iso()
    return stamp, who, stamp, who
