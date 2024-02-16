"""Horses: identity, lifecycle state machine, and ownership shares.

Ownership shares reference owners by plain integer id: the owners
block (migrations 10-14) is built in parallel and is not on main yet,
so ``horse_owners.owner_id`` carries no foreign key (see migration
16). Shares must sum to exactly 10,000 basis points on every change;
there is no silent single-owner default. Every mutation names its
actor, binds SQL parameters, and appends audit in the same
``BEGIN IMMEDIATE`` transaction.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import (
    MAX_NAME,
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

SEXES = ("mare", "gelding", "stallion")
STATUSES = ("expected", "resident", "away", "retired", "deceased")
INITIAL_STATUSES = ("expected", "resident")
TERMINAL_STATUSES = ("retired", "deceased")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "expected": ("resident", "deceased"),
    "resident": ("away", "retired", "deceased"),
    "away": ("resident", "retired", "deceased"),
    "retired": ("deceased",),
    "deceased": (),
}
SORTABLE = ("name", "birth_date", "status", "created_at", "height_cm")
_COLUMNS = {"name": "name", "birth_date": "birth_date", "status": "status",
            "created_at": "created_at", "height_cm": "height_cm"}


def resolve_today(today: date | None) -> date:
    """Yard-local today; an injected date must be a plain date."""
    if today is None:
        return date.today()
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("today must be a date", detail=repr(today))
    return today


def date_not_future(value: str, field: str, today: date) -> str:
    """Validate an ISO date that must not lie after ``today``."""
    cleaned = parse_iso_date(value, field)
    if date.fromisoformat(cleaned) > today:
        raise ValidationError(f"{field} must not be in the future", detail=cleaned)
    return cleaned
