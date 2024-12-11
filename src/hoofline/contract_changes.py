"""Dated contract changes and proration (migration 27).

Package, price, notice period, and fixed end never edit history:
each change is a row effective on a date. A change effective today
or earlier applies immediately; a future change stays ``pending``
until :func:`apply_due_changes` runs. A newer change to the same
field supersedes a pending one, which stays readable as history.
"""

from __future__ import annotations

from hoofline.errors import ValidationError
from hoofline.stock import round_half_up_div
from hoofline.validation import require_int, require_money_cents

FIELDS = ("package", "monthly_cents", "notice_days", "ends_on")


def prorate_monthly(monthly_cents: int, days_used: int, days_in_month: int) -> int:
    """Half-up proration: ``monthly * days_used / days_in_month``."""
    monthly = require_money_cents(monthly_cents, "monthly_cents")
    used = require_int(days_used, "days_used", minimum=0, maximum=31)
    dim = require_int(days_in_month, "days_in_month", minimum=28, maximum=31)
    if used > dim:
        raise ValidationError("days_used exceeds days_in_month", detail=f"{used}>{dim}")
    return round_half_up_div(monthly * used, dim)
