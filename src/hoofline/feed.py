"""Feed, hay, and bedding stock: items, movements, plans, counts.

Quantities are integers in hundredths of the item unit (``*_x100``);
money is integer USD cents per whole unit. On-hand is always the sum
of signed movements and may never go negative: every stock movement
runs inside ``BEGIN IMMEDIATE`` (via :meth:`Store.transaction`),
re-reads on-hand in that transaction, and appends its audit entry in
the same commit. History is never edited: a stock count that finds a
variance writes an ``adjustment`` movement instead of rewriting rows.

``horse_id`` is a plain positive integer reference. The horses domain
lands in a parallel migration block, so this module deliberately does
not foreign-key to a table that may not exist yet; the yard validates
the horse exists at the layer that owns horses.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)

ITEM_KINDS = ("feed", "hay", "bedding", "supplement")
ITEM_UNITS = ("kg", "bale", "bag", "scoop")
ITEM_STATUSES = ("active", "discontinued")
MOVEMENT_KINDS = ("receipt", "issue", "waste", "adjustment")
PLAN_STATUSES = ("draft", "active", "superseded")

# Explicit state machines: any pair not listed is a ConflictError.
ITEM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("discontinued",),
    "discontinued": (),
}
PLAN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active",),
    "active": ("superseded",),
    "superseded": (),
}

MAX_QTY_X100 = 100_000_000
MAX_MEALS_PER_DAY = 12
