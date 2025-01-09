"""Arena blocks (migration 52): maintenance, events, closures.

A block reserves the arena without an owner or fee. Adding one
that overlaps a live booking, another active block, or a linked
lesson is a conflict, never a silent override; cancelling a block
frees its interval. Blocks may run up to seven days.
"""

from __future__ import annotations

import sqlite3

from hoofline.arena_common import (
    BLOCK_KINDS,
    BLOCK_STATUSES,
    BLOCK_TRANSITIONS,
    MAX_BLOCK_MIN,
    audit,
    check_arena_free,
    check_transition,
    clean_interval,
    fetch_ref,
    meta,
    paged,
    stamp,
    total,
)
from hoofline.errors import ConflictError, NotFoundError
from hoofline.records import Page, new_reference, page_of
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_text,
)

_SELECT = (
    "SELECT b.*, a.ref AS arena_ref, a.name AS arena_name"
    " FROM arena_blocks b JOIN arenas a ON a.id = b.arena_id"
)
