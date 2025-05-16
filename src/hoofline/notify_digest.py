"""Digests (migration 79): period summaries of notification traffic.

A period is a day (``2027-01-05``), a month (``2027-01``), or an ISO
week (``2027-W01``). Generation snapshots counts by status for
notifications created in the period -- the stored total always equals
the sum of its status counts (database CHECK) -- plus a plain-text
body breaking the same rows down by event and channel. Regenerating
an existing period conflicts unless ``replace`` is explicit.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from hoofline.errors import ConflictError, ValidationError
from hoofline.notify_common import STATUSES, audit, digest_view, fetch, stamp
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_bool, require_text

_WEEK = re.compile(r"^(\d{4})-W(\d{2})$")
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")


def period_bounds(period: str) -> tuple[str, str, str]:
    """Return ``(period, start, end)`` inclusive dates for a period."""
    cleaned = require_text(period, "period", max_length=10)
    week = _WEEK.match(cleaned)
    if week:
        try:
            start = date.fromisocalendar(int(week[1]), int(week[2]), 1)
        except ValueError:
            raise ValidationError("period week does not exist", detail=cleaned) from None
        return cleaned, start.isoformat(), (start + timedelta(days=6)).isoformat()
    month = _MONTH.match(cleaned)
    if month and len(cleaned) == 7:
        year, mon = int(month[1]), int(month[2])
        if not 1 <= mon <= 12:
            raise ValidationError("period month must be 01-12", detail=cleaned)
        last = calendar.monthrange(year, mon)[1]
        return cleaned, f"{cleaned}-01", f"{cleaned}-{last:02d}"
    day = parse_iso_date(cleaned, "period")
    return day, day, day
