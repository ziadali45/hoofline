"""Shared pricing/billing helpers (migrations 30-34, group 5).

Money is integer USD cents; percentages are integer basis points
(bp); quantities are hundredths (``qty_x100``). Rounding is half-up
and sign-symmetric, computed in integers only, and every stored
line keeps the bp values used so reprints never drift. Nothing is
clamped, defaulted, or skipped: invalid input raises a typed error
(validation 2, not found 3, conflict 4).

``contract_id`` is a plain positive integer with no foreign key:
livery contracts (migrations 25-29) are built in parallel and no
contracts table exists in this tree yet. Services validate the id
shape only and never invent a contract row. See ``docs/billing.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import utc_now_iso
from hoofline.store import append_audit
from hoofline.validation import parse_iso_date, require_actor, require_int, require_text

INVOICE_KINDS = ("livery", "manual", "late_fee")
INVOICE_STATUSES = ("draft", "issued", "part_paid", "paid", "overdue", "void")
PAYMENT_METHODS = ("cash", "card", "transfer", "cheque")
PAYMENT_STATUSES = ("recorded", "cleared", "bounced")
CREDIT_STATUSES = ("issued", "applied")

# Explicit state machines: any pair not listed is a ConflictError
# naming the from/to states. ``overdue`` is stored by the sweep.
INVOICE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("issued", "void"),
    "issued": ("part_paid", "paid", "overdue", "void"),
    "part_paid": ("paid", "overdue"),
    "overdue": ("part_paid", "paid", "void"),
    "paid": ("part_paid", "issued", "overdue"),
    "void": (),
}
PAYMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "recorded": ("cleared",),
    "cleared": ("bounced",),
    "bounced": (),
}
CREDIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "issued": ("applied",),
    "applied": (),
}

MAX_CENTS = 100_000_000_00
MAX_QTY_X100 = 100_000_000
SETTING_KEYS = ("billing_terms_days", "billing_late_fee_bp", "billing_late_fee_cap_cents")
