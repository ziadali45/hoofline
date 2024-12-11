"""Dated contract changes and proration (migration 27).

Package, price, notice period, and fixed end never edit history:
each change is a row effective on a date. A change effective today
or earlier applies immediately; a future change stays ``pending``
until :func:`apply_due_changes` runs. A newer change to the same
field supersedes a pending one, which stays readable as history.
"""

from __future__ import annotations

from hoofline import contract_common as cc
from hoofline.errors import ValidationError
from hoofline.stock import round_half_up_div
from hoofline.validation import (
    parse_iso_date,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)

FIELDS = ("package", "monthly_cents", "notice_days", "ends_on")


def prorate_monthly(monthly_cents: int, days_used: int, days_in_month: int) -> int:
    """Half-up proration: ``monthly * days_used / days_in_month``."""
    monthly = require_money_cents(monthly_cents, "monthly_cents")
    used = require_int(days_used, "days_used", minimum=0, maximum=31)
    dim = require_int(days_in_month, "days_in_month", minimum=28, maximum=31)
    if used > dim:
        raise ValidationError("days_used exceeds days_in_month", detail=f"{used}>{dim}")
    return round_half_up_div(monthly * used, dim)


def _as_int(value: str | None, field: str) -> int:
    text = require_text(value or "", field, max_length=20)
    try:
        return int(text)
    except ValueError:
        raise ValidationError(f"{field} must be an integer", detail=text) from None


def _validate_value(field: str, value: str | None) -> str | None:
    """Normalize a change value to its stored text form."""
    if field == "package":
        return require_choice(value or "", "package", cc.PACKAGES)
    if field == "monthly_cents":
        cents = require_money_cents(_as_int(value, field), field)
        if cents == 0 or cents > cc.MAX_MONTHLY_CENTS:
            raise ValidationError("monthly_cents must be positive", detail=str(cents))
        return str(cents)
    if field == "notice_days":
        days = require_int(_as_int(value, field), field, minimum=0,
                           maximum=cc.MAX_NOTICE_DAYS)
        return str(days)
    return parse_iso_date(value, "ends_on") if value is not None else None


def _current_text(contract: dict[str, object], field: str) -> str | None:
    value = contract[field]
    return None if value is None else str(value)
