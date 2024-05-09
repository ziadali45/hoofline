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
from hoofline.records import new_reference, utc_now_iso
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
    return {"name": require_text(name, "name", max_length=MAX_NAME),
            "breed": require_text(breed, "breed", max_length=MAX_NAME),
            "sex": require_choice(sex, "sex", SEXES),
            "birth_date": date_not_future(birth_date, "birth_date", today),
            "colour": require_text(colour, "colour", max_length=MAX_NAME),
            "height_cm": require_int(height_cm, "height_cm", minimum=80, maximum=220)}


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


def update_horse(
    store: Store, ref: str, *, actor: str, name: str | None = None,
    breed: str | None = None, sex: str | None = None,
    birth_date: str | None = None, colour: str | None = None,
    height_cm: int | None = None, today: date | None = None,
) -> dict[str, object]:
    """Update identity fields; at least one must be given, none defaulted."""
    who = require_actor(actor)
    given = {"name": name, "breed": breed, "sex": sex, "birth_date": birth_date,
             "colour": colour, "height_cm": height_cm}
    if all(value is None for value in given.values()):
        raise ValidationError("update needs at least one field")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        if horse["status"] == "deceased":
            raise ConflictError("a deceased horse cannot be updated", detail=ref)
        merged = {key: (given[key] if given[key] is not None else horse[key])
                  for key in given}
        fields = validate_identity(
            name=str(merged["name"]), breed=str(merged["breed"]),
            sex=str(merged["sex"]), birth_date=str(merged["birth_date"]),
            colour=str(merged["colour"]),
            height_cm=int(str(merged["height_cm"])), today=resolve_today(today))
        changed = sorted(k for k in given if given[k] is not None)
        conn.execute(
            "UPDATE horses SET name = ?, breed = ?, sex = ?, birth_date = ?,"
            " colour = ?, height_cm = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (fields["name"], fields["breed"], fields["sex"], fields["birth_date"],
             fields["colour"], fields["height_cm"], stamp, who, horse["id"]),
        )
        audit_horse(conn, who, "horse.update", horse, {"fields": changed}, stamp)
        return fetch_horse(conn, ref)


def ensure_bookable(horse: dict[str, object]) -> None:
    """Only resident horses take contracts, lessons, or turnout."""
    if horse["status"] != "resident":
        raise ConflictError("horse is not resident and cannot be booked",
                            detail=f"{horse['ref']}: {horse['status']}")


def ensure_not_deceased(horse: dict[str, object], action: str) -> None:
    """Deceased horses accept notes only, no new operational records."""
    if horse["status"] == "deceased":
        raise ConflictError(f"a deceased horse cannot {action}",
                            detail=str(horse["ref"]))


def transition_horse(
    store: Store, ref: str, *, actor: str, to_status: str,
    deceased_on: str | None = None, deceased_note: str | None = None,
    today: date | None = None,
) -> dict[str, object]:
    """Move along TRANSITIONS; deceased requires a date and a note."""
    who = require_actor(actor)
    target = require_choice(to_status, "to_status", STATUSES)
    if target == "deceased":
        if deceased_on is None or deceased_note is None:
            raise ValidationError("deceased requires deceased_on and deceased_note")
        died = date_not_future(deceased_on, "deceased_on", resolve_today(today))
        note: str | None = require_text(deceased_note, "deceased_note")
    elif deceased_on is not None or deceased_note is not None:
        raise ValidationError("deceased fields only apply to the deceased transition")
    else:
        died, note = None, None
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        current = str(horse["status"])
        if target not in TRANSITIONS[current]:
            raise ConflictError(f"cannot move horse from {current} to {target}",
                                detail=str(horse["ref"]))
        if died is not None and died < str(horse["birth_date"]):
            raise ValidationError("deceased_on is before birth_date", detail=died)
        conn.execute(
            "UPDATE horses SET status = ?, deceased_on = ?, deceased_note = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (target, died, note, stamp, who, horse["id"]),
        )
        audit_horse(conn, who, f"horse.{target}", horse,
                    {"from": current, "to": target}, stamp)
        return fetch_horse(conn, ref)


def horse_stats(store: Store, *, today: date | None = None) -> dict[str, object]:
    """Counts for metrics/health: by status, passport risk, active flags."""
    day = resolve_today(today)
    by_status = dict.fromkeys(STATUSES, 0)
    for row in store.query("SELECT status, COUNT(*) AS n FROM horses GROUP BY status"):
        by_status[str(row["status"])] = int(str(row["n"]))
    risk = store.query_one(
        "SELECT"
        " SUM(CASE WHEN p.id IS NULL THEN 1 ELSE 0 END) AS missing,"
        " SUM(CASE WHEN p.expires_on < ? THEN 1 ELSE 0 END) AS expired,"
        " SUM(CASE WHEN p.expires_on BETWEEN ? AND date(?, '+30 days')"
        " THEN 1 ELSE 0 END) AS expires_soon"
        " FROM horses h LEFT JOIN passports p ON p.horse_id = h.id"
        " WHERE h.status IN ('expected', 'resident', 'away')",
        (day.isoformat(), day.isoformat(), day.isoformat()),
    )
    flags = store.query_one("SELECT COUNT(*) AS n FROM horse_flags WHERE is_active = 1")
    stats: dict[str, object] = {"total": sum(by_status.values()), "by_status": by_status,
                                "active_flags": int(str(flags["n"])) if flags else 0}
    for key, column in (("passport_missing", "missing"), ("passport_expired", "expired"),
                        ("passport_expires_soon", "expires_soon")):
        stats[key] = int(str(risk[column] or 0)) if risk else 0
    return stats
