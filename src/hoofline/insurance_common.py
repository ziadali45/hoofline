"""Shared helpers for horse insurance & claims (migrations 115-119).

USD cents, ``YYYY-MM-DD`` dates, UTC ``Z`` stamps; mutations are
``BEGIN IMMEDIATE`` with audit and a named actor. Generic helpers
come from ``facility_common``. See ``docs/insurance.md``.
"""

from __future__ import annotations

import sqlite3
from functools import partial

from hoofline.errors import ConflictError
from hoofline.facility_common import (
    before_filter,
    count,
    exists,
    insert,
    list_joined,
    positive_cents,
    require_status,
    required_note,
    sum_cents,
    window_filter,
)
from hoofline.facility_common import create_row as _create_row
from hoofline.facility_common import fetch_joined as _fetch_joined
from hoofline.facility_common import get_joined as _get_joined
from hoofline.facility_common import move as _move
from hoofline.records import fetch_by_ref
from hoofline.store import domain_audit

__all__ = [
    "before_filter",
    "count",
    "exists",
    "insert",
    "list_joined",
    "positive_cents",
    "require_status",
    "required_note",
    "sum_cents",
    "window_filter",
]

# Explicit state machines: any pair not listed is a ConflictError.
POLICY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "cancelled"),
    "active": ("lapsed", "expired", "cancelled"),
    "lapsed": ("active", "expired", "cancelled"),
    "expired": (),
    "cancelled": (),
}
CLAIM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "submitted": ("under_review", "withdrawn"),
    "under_review": ("approved", "partially_approved", "denied", "withdrawn"),
    "approved": ("paid",),
    "partially_approved": ("paid",),
    "denied": (),
    "paid": (),
    "withdrawn": (),
}
RENEWAL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("offered", "declined", "expired"),
    "offered": ("accepted", "declined", "expired"),
    "accepted": ("completed",),
    "declined": (),
    "expired": (),
    "completed": (),
}
OPEN_CLAIMS = ("submitted", "under_review", "approved", "partially_approved")
OPEN_CLAIMS_SQL = "('submitted', 'under_review', 'approved', 'partially_approved')"
APPROVED_CLAIMS_SQL = "('approved', 'partially_approved', 'paid')"
EXPIRY_WARN_DAYS, CLAIM_AGE_DAYS, REPORT_GRACE_DAYS = 30, 14, 90

audit = domain_audit("insurance")

_TABLES = {
    "policy": "insurance_policies",
    "coverage": "insurance_coverage",
    "claim": "insurance_claims",
    "payout": "insurance_payouts",
    "renewal": "insurance_renewals",
    "horse": "horses",
    "owner": "owners",
}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    return fetch_by_ref(conn, _TABLES, entity, ref)


def check_policy_number(conn: sqlite3.Connection, insurer: object, number: str) -> None:
    """One insurer never reuses a policy number."""
    clash = exists(conn, "SELECT COUNT(*) FROM insurance_policies"
                        " WHERE insurer = ? AND policy_number = ?", (insurer, number))
    if clash:
        raise ConflictError("insurer already uses this policy_number", detail=number)


fetch_joined = partial(_fetch_joined, tables=_TABLES)
get_joined = partial(_get_joined, tables=_TABLES)


_MOVES = {"policy": ("insurance_policies", POLICY_TRANSITIONS),
          "claim": ("insurance_claims", CLAIM_TRANSITIONS),
          "renewal": ("insurance_renewals", RENEWAL_TRANSITIONS)}
move = partial(_move, moves=_MOVES, audit=audit)
create = partial(_create_row, audit=audit)
