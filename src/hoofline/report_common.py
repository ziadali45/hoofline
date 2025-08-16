"""Shared helpers for reports & analytics (migrations 90-94); see docs/reports.md."""

from __future__ import annotations

import re
from datetime import date

from hoofline.errors import ValidationError
from hoofline.store import domain_audit
from hoofline.validation import (
    parse_iso_date,
    require_choice,
    require_int,
    require_text,
    round_half_up_div,
)

KINDS = ("occupancy", "revenue", "ageing", "lessons", "feed_cost", "health", "staff", "summary")
STATUSES, RUN_STATUSES = ("active", "archived"), ("completed", "failed")
BUCKETS = ("not_due", "days_0_30", "days_31_60", "days_61_90", "days_90_plus")
MAX_PERIOD_DAYS, _CODE = 366 * 5, re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,40}$")
audit = domain_audit("report")


def report_code(value: str) -> str:
    """Normalize a definition code: upper case, letters/digits/-/_. """
    cleaned = require_text(value, "code", max_length=41).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("code must be letters, digits, dashes, underscores",
                              detail=cleaned)
    return cleaned


def kind_of(value: str) -> str:
    return require_choice(value, "kind", KINDS)


def period(start: str, end: str) -> tuple[date, date]:
    """Half-open ``[start, end)`` yard dates, bounded and ordered."""
    first = date.fromisoformat(parse_iso_date(start, "period_start"))
    last = date.fromisoformat(parse_iso_date(end, "period_end"))
    if last <= first:
        raise ValidationError("period_end must be after period_start",
                              detail=f"{start}..{end}")
    if (last - first).days > MAX_PERIOD_DAYS:
        raise ValidationError("period is too long", detail=f"max {MAX_PERIOD_DAYS} days")
    return first, last


def bp(numerator: int, denominator: int) -> int | None:
    """Basis points half-up; ``None`` when the denominator is zero."""
    require_int(numerator, "numerator")
    require_int(denominator, "denominator", minimum=0)
    return None if denominator == 0 else round_half_up_div(numerator * 10000, denominator)
