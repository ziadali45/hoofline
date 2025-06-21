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
from datetime import date, timedelta

from hoofline.errors import ValidationError
from hoofline.records import check_transition, fetch_by_ref
from hoofline.records import meta_view as meta
from hoofline.store import domain_audit
from hoofline.validation import parse_iso_date, require_int, round_half_up_div

__all__ = ["check_transition", "meta"]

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


audit = domain_audit("tack")


_TABLES = {"tack item": "tack_items", "owner": "owners", "horse": "horses"}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    return fetch_by_ref(conn, _TABLES, entity, ref)


def item_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    owner_ref = None
    if row["owner_id"] is not None:
        owner = conn.execute("SELECT ref FROM owners WHERE id = ?", (row["owner_id"],)).fetchone()
        owner_ref = str(owner[0]) if owner else None
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]), "kind": str(row["kind"]),
        "name": str(row["name"]), "size": row["size"], "owner_ref": owner_ref,
        "condition": str(row["condition"]), "status": str(row["status"]),
        "purchase_cents": int(str(row["purchase_cents"])),
        "purchased_on": str(row["purchased_on"]), "status_note": row["status_note"],
        **meta(row),
    }


def age_months(purchased_on: str, on: str) -> int:
    """Whole calendar months from purchase to ``on`` (never negative)."""
    start = date.fromisoformat(parse_iso_date(purchased_on, "purchased_on"))
    end = date.fromisoformat(parse_iso_date(on, "on"))
    if end < start:
        raise ValidationError("on must not precede purchased_on", detail=on)
    months = (end.year - start.year) * 12 + end.month - start.month
    return months - (1 if end.day < start.day else 0)


def depreciated_cents(purchase_cents: int, purchased_on: str, on: str) -> int:
    """Straight-line over 60 months, half-up, floored at zero.

    ``max(0, purchase - round_half_up(purchase * age_months / 60))``:
    full value at purchase, half at 30 months, zero at 60 and after.
    """
    purchase = require_int(purchase_cents, "purchase_cents", minimum=0)
    age = age_months(purchased_on, on)
    return max(0, purchase - round_half_up_div(purchase * age, DEPRECIATION_MONTHS))


def fit_due_on(last_fit_on: str) -> str:
    """Next saddle fit check: 180 days after the last one."""
    day = date.fromisoformat(parse_iso_date(last_fit_on, "last_fit_on"))
    return (day + timedelta(days=FIT_CHECK_DAYS)).isoformat()


def item_label(conn: sqlite3.Connection, item_id: object) -> tuple[str | None, str | None]:
    """``(ref, name)`` for an item id, for child-record views."""
    row = conn.execute("SELECT ref, name FROM tack_items WHERE id = ?", (item_id,)).fetchone()
    return (str(row[0]), str(row[1])) if row else (None, None)


def active_loan(conn: sqlite3.Connection, item_id: object) -> dict[str, object] | None:
    """The item's unreturned loan row, or None."""
    row = conn.execute(
        "SELECT * FROM tack_loans WHERE item_id = ? AND returned_at IS NULL",
        (item_id,)).fetchone()
    return dict(row) if row is not None else None
