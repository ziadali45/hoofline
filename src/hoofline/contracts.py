"""Livery contracts: creation, reads, and lifecycle (migration 25).

A contract binds one horse to one of its (co-)owners under a package
(full/part/grass/retirement/rehab) at a monthly price in USD cents.
Drafts may multiply; at most one contract per horse is live
(active/suspended/notice), enforced in the transaction and by a
partial unique index. History is never edited: package and price
changes are dated rows (see :mod:`hoofline.contract_changes`).
"""

from __future__ import annotations

from hoofline.contract_common import MAX_MONTHLY_CENTS, MAX_NOTICE_DAYS, PACKAGES
from hoofline.errors import ValidationError
from hoofline.validation import (
    parse_iso_date,
    require_choice,
    require_int,
    require_money_cents,
)


def validate_terms(
    *, package: str, monthly_cents: int, starts_on: str, ends_on: str | None, notice_days: int
) -> dict[str, object]:
    """Validate the commercial terms shared by create and change."""
    starts = parse_iso_date(starts_on, "starts_on")
    ends = parse_iso_date(ends_on, "ends_on") if ends_on is not None else None
    if ends is not None and ends <= starts:
        raise ValidationError("ends_on must be after starts_on", detail=f"{starts}..{ends}")
    monthly = require_money_cents(monthly_cents, "monthly_cents")
    if monthly == 0 or monthly > MAX_MONTHLY_CENTS:
        raise ValidationError(
            "monthly_cents must be positive", detail=f"{monthly} (max {MAX_MONTHLY_CENTS})"
        )
    return {
        "package": require_choice(package, "package", PACKAGES),
        "monthly_cents": monthly,
        "starts_on": starts,
        "ends_on": ends,
        "notice_days": require_int(notice_days, "notice_days", minimum=0, maximum=MAX_NOTICE_DAYS),
    }
