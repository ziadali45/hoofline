"""Shared KPI arithmetic for reports (migration 82 snapshots).

Every KPI prints numerator, denominator, and basis points — never
a bare percent. Ratios are integer bp rounded half-up; a zero
denominator yields ``value_bp = None`` with the counts still
shown, never a fabricated 0% or 100%. Money stays USD cents.
Periods are inclusive yard-local dates ``[start, end]``.
"""

from __future__ import annotations

from datetime import date

from hoofline.errors import ValidationError
from hoofline.validation import parse_iso_date, round_half_up_div

REPORT_KINDS = ("occupancy", "revenue", "arrears", "lessons", "feed_cost", "health", "staff")
MAX_PERIOD_DAYS = 3660


def period(start: str, end: str) -> tuple[date, date, int]:
    """Validate an inclusive period; returns (start, end, days)."""
    first = date.fromisoformat(parse_iso_date(start, "period_start"))
    last = date.fromisoformat(parse_iso_date(end, "period_end"))
    if last < first:
        raise ValidationError("period_end must not precede period_start", detail=end)
    days = (last - first).days + 1
    if days > MAX_PERIOD_DAYS:
        raise ValidationError("period is too long", detail=f"{days} days")
    return first, last, days


def kpi(kind: str, numerator: int, denominator: int, **extra: object) -> dict[str, object]:
    """One KPI payload: counts always, bp only when defined."""
    if kind not in REPORT_KINDS:
        raise ValidationError("unknown report kind", detail=kind)
    value_bp = round_half_up_div(numerator * 10000, denominator) if denominator > 0 else None
    payload: dict[str, object] = {
        "kind": kind,
        "numerator": numerator,
        "denominator": denominator,
        "value_bp": value_bp,
    }
    payload.update(extra)
    return payload


def overlap_days(start: date, end: date, first: date, last: date) -> int:
    """Inclusive days shared by [start, end] and [first, last]."""
    low, high = max(start, first), min(end, last)
    return max(0, (high - low).days + 1)


def optional_date(value: object, fallback: date) -> date:
    return date.fromisoformat(str(value)) if value else fallback
