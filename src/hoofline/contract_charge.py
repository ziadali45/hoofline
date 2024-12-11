"""Prorated contract charge for a period (migration 27 pricing).

Segments split at calendar-month and rate-change boundaries; each
segment is half-up prorated by its own month length, so a mid-month
price change prices both sides exactly. Only billable contracts
(active/notice) can be charged; suspended never bills.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from hoofline import contract_common as cc
from hoofline.contract_changes import prorate_monthly
from hoofline.errors import ConflictError, ValidationError
from hoofline.store import Store
from hoofline.validation import parse_iso_date


def _monthly_timeline(store: Store, contract: dict[str, object]) -> list[tuple[str, int]]:
    """(effective_on, monthly_cents) points, earliest first.

    The base rate is the first change's old value when changes
    exist, else the contract's current rate; superseded rows are
    history only and never price a period.
    """
    rows = store.query(
        "SELECT effective_on, old_value, new_value FROM contract_changes"
        " WHERE contract_id = ? AND field = 'monthly_cents' AND status != 'superseded'"
        " ORDER BY effective_on, id",
        (contract["id"],),
    )
    if not rows:
        return [(str(contract["starts_on"]), int(str(contract["monthly_cents"])))]
    points = [(str(contract["starts_on"]), int(str(rows[0]["old_value"])))]
    points += [(str(row["effective_on"]), int(str(row["new_value"]))) for row in rows]
    return points


def _rate_on(points: list[tuple[str, int]], day: date) -> int:
    rate = points[0][1]
    for effective, cents in points:
        if date.fromisoformat(effective) <= day:
            rate = cents
    return rate


def charge_for_period(
    store: Store, *, ref: str, period_start: str, period_end: str
) -> dict[str, object]:
    """Prorated base charge for ``[period_start, period_end)``."""
    start = date.fromisoformat(parse_iso_date(period_start, "period_start"))
    end = date.fromisoformat(parse_iso_date(period_end, "period_end"))
    if end <= start:
        raise ValidationError("period_end must be after period_start", detail=period_end)
    contract = cc.fetch_contract(store.conn, ref)
    if str(contract["status"]) not in cc.BILLABLE_STATUSES:
        raise ConflictError(f"a {contract['status']} contract is not billable", detail=ref)
    if start < date.fromisoformat(str(contract["starts_on"])):
        raise ValidationError("period starts before the contract", detail=period_start)
    points = _monthly_timeline(store, contract)
    segments: list[dict[str, object]] = []
    cursor = start
    while cursor < end:
        month_end = date(
            cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1]
        )
        seg_end = min(end, month_end + timedelta(days=1))
        for effective, _cents in points:
            boundary = date.fromisoformat(effective)
            if cursor < boundary < seg_end:
                seg_end = boundary
        days = (seg_end - cursor).days
        dim = calendar.monthrange(cursor.year, cursor.month)[1]
        rate = _rate_on(points, cursor)
        segments.append(
            {
                "from": cursor.isoformat(),
                "to": seg_end.isoformat(),
                "days": days,
                "days_in_month": dim,
                "monthly_cents": rate,
                "amount_cents": prorate_monthly(rate, days, dim),
            }
        )
        cursor = seg_end
    return {
        "contract_ref": ref,
        "period_start": period_start,
        "period_end": period_end,
        "segments": segments,
        "total_cents": sum(int(str(seg["amount_cents"])) for seg in segments),
    }
