"""Shared helpers for competitions & entries (migrations 65-69).

Money is integer USD cents, scores are integer hundredths, and
refunds are integer basis points rounded half-up. Every mutation
runs in a ``BEGIN IMMEDIATE`` transaction with its audit entry in
the same commit. An entry's fee is a snapshot of the class fee at
entry time: later class price changes never rewrite entered fees.
See ``docs/competitions.md``.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, require_sort, utc_now_iso
from hoofline.store import Store, audit_entry
from hoofline.validation import parse_iso_date, require_text, round_half_up_div

COMPETITION_STATUSES = ("draft", "open", "closed", "running", "finished", "cancelled")
ENTRY_STATUSES = ("entered", "withdrawn", "started", "placed", "eliminated", "retired")
FEE_STATUSES = ("pending", "invoiced", "partially_refunded", "refunded", "void")
RESULT_OUTCOMES = ("placed", "eliminated", "retired")

# Explicit state machines: any pair not listed is a ConflictError.
COMPETITION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("open", "cancelled"),
    "open": ("closed", "cancelled"),
    "closed": ("running",),
    "running": ("finished",),
    "finished": (),
    "cancelled": (),
}
ENTRY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "entered": ("withdrawn", "started"),
    "started": ("placed", "eliminated", "retired"),
    "withdrawn": (),
    "placed": (),
    "eliminated": (),
    "retired": (),
}

MAX_ENTRIES_LIMIT = 1000
_CODE = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,30}$")
