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
from datetime import date

from hoofline.errors import ConflictError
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
from hoofline.store import domain_audit

__all__ = [
    "Page", "add_days", "check_transition", "choice_filters", "days_between",
    "label_fields", "meta", "new_reference", "note_rule", "paged_view",
    "parse_today", "ref_filter", "update_row", "utc_now_iso", "where_of",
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
