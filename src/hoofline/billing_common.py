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


def round_half_up_div(numerator: int, denominator: int) -> int:
    """Integer ``round(numerator / denominator)``, halves up.

    Sign-symmetric: a credit of the same magnitude rounds the same
    way as the charge it reverses. Exact integer arithmetic only.
    """
    require_int(numerator, "numerator")
    require_int(denominator, "denominator", minimum=1)
    if numerator >= 0:
        return (2 * numerator + denominator) // (2 * denominator)
    return -round_half_up_div(-numerator, denominator)


def bp_of(amount_cents: int, bp: int) -> int:
    """``round_half_up(amount_cents * bp / 10000)`` for tax/discount."""
    require_int(amount_cents, "amount_cents")
    require_int(bp, "bp", minimum=0, maximum=10000)
    return round_half_up_div(amount_cents * bp, 10000)


def line_amounts(
    qty_x100: int, unit_cents: int, discount_bp: int, tax_bp: int
) -> tuple[int, int, int]:
    """(amount, discount, tax) cents for one invoice line.

    Gross is ``round_half_up(qty_x100 * unit_cents / 100)``; the
    discount is bp of gross; the stored amount is gross minus
    discount; tax is bp of the discounted amount. Each step rounds
    half-up exactly once, in this order, and is shown on the line.
    """
    gross = round_half_up_div(qty_x100 * unit_cents, 100)
    discount = bp_of(gross, discount_bp)
    amount = gross - discount
    return amount, discount, bp_of(amount, tax_bp)




def prorate_monthly(monthly_cents: int, days_used: int, days_in_month: int) -> int:
    """``round_half_up(monthly * days_used / days_in_month)`` in cents."""
    require_int(monthly_cents, "monthly_cents", minimum=0, maximum=MAX_CENTS)
    require_int(days_used, "days_used", minimum=0, maximum=31)
    require_int(days_in_month, "days_in_month", minimum=28, maximum=31)
    if days_used > days_in_month:
        raise ValidationError(
            "days_used exceeds days_in_month", detail=f"{days_used} > {days_in_month}"
        )
    return round_half_up_div(monthly_cents * days_used, days_in_month)


def late_fee_cents(balance_cents: int, bp: int, periods: int, cap_cents: int | None) -> int:
    """Late fee: bp per started 30-day period on the balance, capped.

    ``min(cap, round_half_up(balance * bp * periods / 10000))``;
    the cap applies only when explicitly configured, never silently.
    """
    require_int(balance_cents, "balance_cents", minimum=0, maximum=MAX_CENTS)
    require_int(periods, "periods", minimum=1)
    fee = round_half_up_div(balance_cents * bp * periods, 10000)
    if cap_cents is not None:
        require_int(cap_cents, "cap_cents", minimum=0, maximum=MAX_CENTS)
        fee = min(fee, cap_cents)
    return fee


def check_transition(
    table: dict[str, tuple[str, ...]], entity: str, current: str, target: str
) -> None:
    """Raise ConflictError naming from/to for any unlisted pair."""
    if target not in table.get(current, ()):
        raise ConflictError(
            f"{entity} cannot move from {current} to {target}",
            detail=f"{current} -> {target}",
        )


def audit(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity_type: str,
    entity_id: str,
    detail: dict[str, object],
    stamp: str,
) -> None:
    """Append the audit entry inside the mutation's transaction."""
    append_audit(
        conn, actor=actor, action=action, entity_type=entity_type,
        entity_id=entity_id, detail=detail, at=stamp,
    )


def clean_code(value: str, field: str = "code") -> str:
    """Price/line code: upper-case letters, digits, and dashes."""
    cleaned = require_text(value, field, max_length=40).upper()
    if not all(ch.isalnum() or ch == "-" for ch in cleaned) or cleaned.startswith("-"):
        raise ValidationError(f"{field} must be letters, digits, dashes", detail=cleaned)
    return cleaned


def clean_contract_id(value: int | None) -> int | None:
    """Plain positive contract reference; no FK exists yet (see header)."""
    if value is None:
        return None
    return require_int(value, "contract_id", minimum=1)


def clean_period(start: str, end: str) -> tuple[str, str, date, date]:
    """Validate a half-open [start, end) yard-date period."""
    first = parse_iso_date(start, "period_start")
    last = parse_iso_date(end, "period_end")
    first_day, last_day = date.fromisoformat(first), date.fromisoformat(last)
    if last_day <= first_day:
        raise ValidationError("period_end must be after period_start", detail=f"{first}..{last}")
    return first, last, first_day, last_day
