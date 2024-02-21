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
_COLUMNS = {field: field for field in SORTABLE}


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


def validate_identity(
    *, name: str, breed: str, sex: str, birth_date: str, colour: str,
    height_cm: int, today: date,
) -> dict[str, object]:
    """Validate the identity fields shared by add and update."""
    return {
        "name": require_text(name, "name", max_length=MAX_NAME),
        "breed": require_text(breed, "breed", max_length=MAX_NAME),
        "sex": require_choice(sex, "sex", SEXES),
        "birth_date": date_not_future(birth_date, "birth_date", today),
        "colour": require_text(colour, "colour", max_length=MAX_NAME),
        "height_cm": require_int(height_cm, "height_cm", minimum=80, maximum=220),
    }


def fetch_horse(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """One horse row by reference inside a transaction, or NotFound."""
    cleaned = require_text(ref, "horse ref", max_length=20)
    row = conn.execute("SELECT * FROM horses WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("horse not found", detail=cleaned)
    return dict(row)


def get_horse(store: Store, ref: str) -> dict[str, object]:
    """One horse row by reference (read path)."""
    return fetch_horse(store.conn, ref)


def audit_horse(
    conn: sqlite3.Connection, actor: str, action: str,
    horse: dict[str, object], detail: dict[str, object], stamp: str,
) -> None:
    """Append the audit entry for one horse mutation."""
    append_audit(conn, actor=actor, action=action, entity_type="horse",
                 entity_id=str(horse["ref"]), detail=detail, at=stamp)


def add_horse(
    store: Store, *, actor: str, name: str, breed: str, sex: str,
    birth_date: str, colour: str, height_cm: int, status: str,
    today: date | None = None,
) -> dict[str, object]:
    """Create a horse as ``expected`` or ``resident``; status is explicit."""
    who = require_actor(actor)
    fields = validate_identity(name=name, breed=breed, sex=sex, birth_date=birth_date,
                               colour=colour, height_cm=height_cm,
                               today=resolve_today(today))
    fields["status"] = require_choice(status, "status", INITIAL_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        for _attempt in range(5):
            ref = new_reference("HRS")
            try:
                conn.execute(
                    "INSERT INTO horses (ref, name, breed, sex, birth_date, colour,"
                    " height_cm, status, created_at, created_by, updated_at, updated_by)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (ref, fields["name"], fields["breed"], fields["sex"],
                     fields["birth_date"], fields["colour"], fields["height_cm"],
                     fields["status"], stamp, who, stamp, who),
                )
                break
            except sqlite3.IntegrityError:
                continue
        else:
            raise ConflictError("could not allocate a unique horse reference")
        horse = fetch_horse(conn, ref)
        audit_horse(conn, who, "horse.add", horse, {"status": fields["status"]}, stamp)
    return horse
