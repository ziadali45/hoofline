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
            date(cursor.year + 1, 1, 1) if cursor.month == 12
            else date(cursor.year, cursor.month + 1, 1)
        )
        segment_end = min(next_month, end)
        segments.append((cursor, segment_end, (segment_end - cursor).days, days_in_month))
        cursor = segment_end
    return segments
