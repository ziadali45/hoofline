"""Shared helpers for breeding & foaling (migrations 110-114).

Money is integer USD cents; dates are yard-local ``YYYY-MM-DD``
and timestamps UTC ISO with ``Z``. Every mutation runs in a
``BEGIN IMMEDIATE`` transaction (``Store.transaction``) with its
audit entry in the same commit, and names its actor. Generic
paging/note/date helpers are reused from
:mod:`hoofline.facility_common` rather than copied; enum tuples
live in the migration module so DDL CHECKs and validation can
never drift. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import date

from hoofline.errors import ConflictError, ValidationError
from hoofline.facility_common import (
    add_days,
    days_between,
    label_fields,
    note_rule,
    paged_view,
    parse_today,
    ref_filter,
    update_row,
)
from hoofline.records import (
    Page,
    check_transition,
    choice_filters,
    fetch_by_ref,
    new_reference,
    utc_now_iso,
    where_of,
)
from hoofline.records import meta_view as meta
from hoofline.store import Store, domain_audit
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)

__all__ = [
    "Page", "add_days", "check_transition", "choice_filters", "days_between",
    "label_fields", "meta", "new_reference", "note_rule", "optional_text",
    "paged_view", "parse_iso_date", "parse_today", "ref_filter",
    "require_actor", "require_choice", "require_int", "require_money_cents",
    "require_text", "update_row", "utc_now_iso", "where_of",
]

# Explicit state machines: any pair not listed is a ConflictError.
PROFILE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("resting", "retired"), "resting": ("active", "retired"),
    "retired": (),
}
COVERING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "booked": ("completed", "cancelled"), "completed": (), "cancelled": (),
}
REGISTRATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("registered", "rejected", "withdrawn"),
    "registered": (), "rejected": (), "withdrawn": (),
}

# Equine gestation averages ~340 days; checks have method-specific
# earliest reliable days after covering; breeding starts at 3 years.
GESTATION_DAYS, MIN_BREEDING_AGE_YEARS = 340, 3
CHECK_MIN_DAYS = {"ultrasound": 12, "palpation": 30, "blood": 45, "urine": 90}
GESTATION_MIN_DAYS, GESTATION_MAX_DAYS = 300, 400

audit = domain_audit("breeding")

_TABLES = {
    "breeding profile": "breeding_profiles", "covering": "coverings",
    "pregnancy check": "pregnancy_checks", "foaling": "foalings",
    "foal registration": "foal_registrations", "horse": "horses",
}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    return fetch_by_ref(conn, _TABLES, entity, ref)


def fetch_horse(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """One horse row by ref, or NotFound naming the horse."""
    return fetch_ref(conn, "horse", ref)


def age_years_on(birth_date: str, on: str) -> int:
    """Whole years old on a yard date (birthday reached counts)."""
    born, day = date.fromisoformat(birth_date), date.fromisoformat(on)
    years = day.year - born.year
    if (day.month, day.day) < (born.month, born.day):
        years -= 1
    return years


def check_breeding_age(horse: dict[str, object], on: str) -> None:
    """Refuse breeding a horse under the minimum age on ``on``."""
    if age_years_on(str(horse["birth_date"]), on) < MIN_BREEDING_AGE_YEARS:
        raise ConflictError(
            f"horse is under {MIN_BREEDING_AGE_YEARS} years on {on}",
            detail=str(horse["ref"]))


def check_horse_breedable(horse: dict[str, object], role: str) -> None:
    """Sex must match the role; expected/deceased cannot breed.

    A gelding matches neither role, so geldings are refused here
    with the same message as any other sex/role mismatch.
    """
    if horse["sex"] != role:
        raise ConflictError(f"{horse['sex']} horse cannot enrol as {role}",
                            detail=str(horse["ref"]))
    if horse["status"] in ("expected", "deceased"):
        raise ConflictError(f"{horse['status']} horse cannot breed",
                            detail=str(horse["ref"]))


def profile_for_horse(conn: sqlite3.Connection,
                      horse_id: object) -> dict[str, object] | None:
    row = conn.execute("SELECT * FROM breeding_profiles WHERE horse_id = ?",
                       (horse_id,)).fetchone()
    return dict(row) if row else None



def require_active_profile(conn: sqlite3.Connection, horse: dict[str, object],
                           role: str, on: str) -> dict[str, object]:
    """The horse's active profile covering ``on``, or Conflict.

    Missing, wrong-role, resting/retired, and out-of-window
    profiles all refuse; nothing is silently defaulted.
    """
    profile = profile_for_horse(conn, horse["id"])
    if profile is None:
        raise ConflictError(f"horse has no breeding profile as {role}",
                            detail=str(horse["ref"]))
    if profile["role"] != role or profile["status"] != "active":
        raise ConflictError(
            f"breeding profile is {profile['status']} {profile['role']}",
            detail=str(profile["ref"]))
    start, end = profile["available_from"], profile["available_to"]
    if (start is not None and on < str(start)) or (end is not None and on > str(end)):
        raise ConflictError("covering date outside availability window",
                            detail=str(profile["ref"]))
    return profile


def expected_foaling_on(covering_on: str) -> str:
    """Covering date plus the standard 340-day gestation."""
    return add_days(covering_on, GESTATION_DAYS)


def live_foals(outcome: str, foal_count: int) -> int:
    """Live foals from a foaling outcome: mixed twins yield one."""
    if outcome == "live":
        return foal_count
    return 1 if outcome == "mixed" else 0


def labelled(alias: str, prefix: str) -> str:
    """``alias.ref/name AS prefix_ref/prefix_name`` select columns."""
    return f"{alias}.ref AS {prefix}_ref, {alias}.name AS {prefix}_name"


def join_horse(alias: str, fk_column: str) -> str:
    """Join horses under ``alias`` on a static FK column fragment."""
    return f" JOIN horses {alias} ON {alias}.id = {fk_column}"


def fetch_joined(conn: sqlite3.Connection, entity: str, ref: str,
                 select: str, alias: str) -> dict[str, object]:
    """Joined row by ref; the plain fetch raises NotFound first."""
    fetch_ref(conn, entity, ref)
    row = conn.execute(select + f" WHERE {alias}.ref = ?",
                       (ref.strip(),)).fetchone()
    return dict(row)


View = Callable[[dict[str, object]], dict[str, object]]


def get_joined(store: Store, entity: str, ref: str, select: str,
               alias: str, view: View) -> dict[str, object]:
    """One joined record by ref, rendered by its domain view."""
    with store.transaction() as conn:
        return view(fetch_joined(conn, entity, ref, select, alias))



def view_of(conn: sqlite3.Connection, entity: str, ref: str, select: str,
            alias: str, view: View) -> dict[str, object]:
    """Joined view by ref inside a transaction, spelled once."""
    return view(fetch_joined(conn, entity, ref, select, alias))



def window_clauses(clauses: list[str], params: list[object], column: str,
                   from_on: str | None, to_on: str | None) -> None:
    """Append an inclusive date-window filter, validated once."""
    start = parse_iso_date(from_on, "from_on") if from_on is not None else None
    end = parse_iso_date(to_on, "to_on") if to_on is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not precede from_on", detail=end)
    if start is not None:
        clauses.append(f"{column} >= ?")
        params.append(start)
    if end is not None:
        clauses.append(f"{column} <= ?")
        params.append(end)
