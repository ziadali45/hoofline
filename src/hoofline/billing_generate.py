"""Monthly livery invoice generation (migrations 31-32).

The billing period is half-open [start, end) and is split at
calendar-month boundaries; each segment is prorated as
``round_half_up(monthly_cents * days_used / days_in_month)`` and
becomes its own line showing the days and monthly rate, so a
February leap year and a 31-day month each price exactly.
Generation is idempotent per (owner, contract, period) through a
unique generation key: a re-run returns the existing invoice
flagged ``already_generated`` instead of billing twice.
"""

from __future__ import annotations

import calendar
from datetime import date

from hoofline.billing_common import (
    MAX_CENTS,
    clean_code,
    clean_contract_id,
    clean_period,
    prorate_monthly,
)
from hoofline.errors import ValidationError
from hoofline.invoices import LineInput, create_invoice_conn, view_conn
from hoofline.pricing import price_at_conn
from hoofline.store import Store
from hoofline.validation import require_actor, require_int


def month_segments(start: date, end: date) -> list[tuple[date, date, int, int]]:
    """Split [start, end) into (seg_start, seg_end, days, days_in_month)."""
    segments: list[tuple[date, date, int, int]] = []
    cursor = start
    while cursor < end:
        days_in_month = calendar.monthrange(cursor.year, cursor.month)[1]
        next_month = (
            date(cursor.year + 1, 1, 1)
            if cursor.month == 12
            else date(cursor.year, cursor.month + 1, 1)
        )
        segment_end = min(next_month, end)
        segments.append((cursor, segment_end, (segment_end - cursor).days, days_in_month))
        cursor = segment_end
    return segments


def livery_lines(
    monthly_cents: int,
    start: date,
    end: date,
    *,
    code: str,
    tax_bp: int,
    contract_id: int | None,
) -> list[LineInput]:
    """One prorated line per month segment, arithmetic in the text."""
    monthly = require_int(monthly_cents, "monthly_cents", minimum=1, maximum=MAX_CENTS)
    lines: list[LineInput] = []
    for seg_start, seg_end, days, days_in_month in month_segments(start, end):
        amount = prorate_monthly(monthly, days, days_in_month)
        lines.append(
            LineInput(
                code=code,
                description=(
                    f"Livery {seg_start.isoformat()}..{seg_end.isoformat()}"
                    f" ({days}/{days_in_month} days at {monthly} cents/month)"
                ),
                qty_x100=100,
                unit_cents=amount,
                tax_bp=tax_bp,
                contract_id=contract_id,
            )
        )
    return lines


def generate_invoice(
    store: Store,
    *,
    actor: str,
    owner_id: int,
    period_start: str,
    period_end: str,
    monthly_cents: int | None = None,
    price_code: str | None = None,
    contract_id: int | None = None,
    tax_bp: int = 0,
    code: str = "LIVERY",
    terms_days: int | None = None,
) -> dict[str, object]:
    """Generate a draft livery invoice; re-runs return the existing one.

    Exactly one of ``monthly_cents`` / ``price_code`` prices the month.
    """
    who = require_actor(actor)
    start, end, first, last = clean_period(period_start, period_end)
    contract = clean_contract_id(contract_id)
    clean = clean_code(code)
    tax = require_int(tax_bp, "tax_bp", minimum=0, maximum=10000)
    if (monthly_cents is None) == (price_code is None):
        raise ValidationError("pass exactly one of monthly_cents or price_code")
    key = f"livery:{owner_id}:{contract if contract is not None else '-'}:{start}:{end}"
    with store.transaction() as conn:
        existing = conn.execute(
            "SELECT * FROM invoices WHERE generation_key = ?", (key,)
        ).fetchone()
        if existing is not None:
            view = view_conn(conn, dict(existing))
            view["already_generated"] = True
            return view
        monthly = monthly_cents
        if price_code is not None:
            price = price_at_conn(conn, price_code, start)
            monthly = int(str(price["unit_cents"]))
            tax = int(str(price["tax_bp"]))
            clean = str(price["code"])
        if monthly is None:
            raise RuntimeError("monthly rate must not be None")
        lines = livery_lines(monthly, first, last, code=clean, tax_bp=tax, contract_id=contract)
        row = create_invoice_conn(
            conn,
            actor=who,
            owner_id=owner_id,
            contract_id=contract,
            kind="livery",
            period_start=start,
            period_end=end,
            lines=lines,
            terms_days=terms_days,
            generation_key=key,
        )
        view = view_conn(conn, row)
        view["already_generated"] = False
        return view
