"""Shared helpers for tack & equipment (migrations 70-74, group 13).

Money is integer USD cents; dates are yard-local ``YYYY-MM-DD``
and timestamps UTC ISO with ``Z``. Every mutation runs in a
``BEGIN IMMEDIATE`` transaction with its audit entry in the same
commit. Condition ``repair`` and status ``repair`` move together:
an item in repair can neither be assigned nor loaned. Saddle fit
checks fall due every 180 days; depreciation is straight-line
over 60 months. See ``docs/tack.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import NotFoundError
from hoofline.lesson_common import check_transition
from hoofline.store import append_audit
from hoofline.validation import require_text

__all__ = ["check_transition"]

KINDS = ("saddle", "bridle", "rug", "boots", "other")
CONDITIONS = ("new", "good", "worn", "repair")
STATUSES = ("in_use", "stored", "repair", "retired", "lost")
MAINTENANCE_KINDS, CHECK_RESULTS = ("clean", "repair", "fit_check"), ("pass", "fail")
TERMINAL_STATUSES = ("retired", "lost")

# Explicit state machine: any pair not listed is a ConflictError.
# ``in_use`` is entered only by assignment, left by unassign, a
# failed check, repair, retirement, or loss.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "stored": ("in_use", "repair", "retired", "lost"),
    "in_use": ("stored", "repair", "retired", "lost"),
    "repair": ("stored", "retired", "lost"), "retired": (), "lost": (),
}
FIT_CHECK_DAYS, DEPRECIATION_MONTHS = 180, 60


def audit(conn: sqlite3.Connection, actor: str, action: str, entity_id: str,
          detail: dict[str, object], at: str) -> None:
    """Audit one tack mutation inside its transaction."""
    append_audit(conn, actor=actor, action=action, entity_type="tack",
                 entity_id=entity_id, detail=detail, at=at)


_TABLES = {"tack item": "tack_items", "owner": "owners", "horse": "horses"}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, f"{entity} ref", max_length=20)
    row = conn.execute(f"SELECT * FROM {_TABLES[entity]} WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{entity} not found", detail=cleaned)
    return dict(row)
