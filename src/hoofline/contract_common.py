"""Shared helpers for livery contracts (migrations 25-29, group 4).

Contracts reference real owner and horse rows: ``owner_id`` and
``horse_id`` are foreign keys, and the service additionally checks
that the owner is a (co-)owner of the horse in ``horse_owners``.
Money is integer USD cents; dates are yard-local ``YYYY-MM-DD``.
Every mutation runs in ``BEGIN IMMEDIATE`` with bound parameters and
an audit entry in the same transaction. See ``docs/livery.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import require_actor, require_text

PACKAGES = ("full", "part", "grass", "retirement", "rehab")
STATUSES = ("draft", "active", "suspended", "notice", "ended", "cancelled")
# One live contract per horse: these statuses occupy the horse.
LIVE_STATUSES = ("active", "suspended", "notice")
# Billing (group 5) may only charge these; suspended never bills.
BILLABLE_STATUSES = ("active", "notice")
TERMINAL_STATUSES = ("ended", "cancelled")

# Explicit state machine: any pair not listed is a ConflictError.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "cancelled"),
    "active": ("suspended", "notice"),
    "suspended": ("active", "notice"),
    "notice": ("ended",),
    "ended": (),
    "cancelled": (),
}

MAX_MONTHLY_CENTS = 100_000_000
MAX_NOTICE_DAYS = 365


def resolve_today(today: date | None) -> date:
    """Yard-local today; an injected date must be a plain date."""
    if today is None:
        return date.today()
    if isinstance(today, datetime) or not isinstance(today, date):
        raise ValidationError("today must be a date", detail=repr(today))
    return today


def fetch_contract(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """One contract row by ``CON-`` reference, or NotFoundError."""
    cleaned = require_text(ref, "contract ref", max_length=20)
    row = conn.execute("SELECT * FROM contracts WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("contract not found", detail=cleaned)
    return dict(row)


def audit_contract(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    contract: dict[str, object],
    detail: dict[str, object],
    stamp: str,
) -> None:
    """Append the audit entry for one contract mutation."""
    append_audit(
        conn,
        actor=require_actor(actor),
        action=action,
        entity_type="contract",
        entity_id=str(contract["ref"]),
        detail=detail,
        at=stamp,
    )


def require_transition(contract: dict[str, object], target: str) -> None:
    """Raise ConflictError naming from/to for unlisted transitions."""
    current = str(contract["status"])
    if target not in TRANSITIONS.get(current, ()):
        raise ConflictError(
            f"contract cannot move from {current} to {target}",
            detail=f"{contract['ref']}: {current} -> {target}",
        )
