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
