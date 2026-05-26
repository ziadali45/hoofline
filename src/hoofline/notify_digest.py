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
import sqlite3
from datetime import date, timedelta

from hoofline.errors import ConflictError, ValidationError
from hoofline.notify_common import STATUSES, audit, digest_view, fetch, stamp
from hoofline.records import Page, filtered_page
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


def _breakdown(conn: sqlite3.Connection, column: str, start: str, end: str) -> list[str]:
    rows = conn.execute(
        f"SELECT {column} AS name, COUNT(*) AS n FROM notifications"
        " WHERE date(created_at) BETWEEN ? AND ? GROUP BY name ORDER BY name",
        (start, end),
    ).fetchall()
    return [f"  {row['name']}: {row['n']}" for row in rows] or ["  (none)"]


def generate_digest(
    store: Store, *, actor: str, period: str, replace: bool = False, at: str | None = None
) -> dict[str, object]:
    """Snapshot one period's notification counts and summary body."""
    who, moment = require_actor(actor), stamp(at)
    require_bool(replace, "replace")
    clean, start, end = period_bounds(period)
    with store.transaction() as conn:
        existing = conn.execute("SELECT id FROM digests WHERE period = ?", (clean,)).fetchone()
        if existing is not None and not replace:
            raise ConflictError(
                "digest already generated for this period; pass replace to regenerate", detail=clean
            )
        counts = dict.fromkeys(STATUSES, 0)
        for row in conn.execute(
            "SELECT status, COUNT(*) AS n FROM notifications"
            " WHERE date(created_at) BETWEEN ? AND ? GROUP BY status",
            (start, end),
        ):
            counts[str(row["status"])] = int(row["n"])
        total = sum(counts.values())
        lines = [
            f"Notifications digest {clean} ({start} to {end})",
            f"total: {total}",
            *[f"{status}: {counts[status]}" for status in STATUSES],
            "by event:",
            *_breakdown(conn, "event", start, end),
            "by channel:",
            *_breakdown(conn, "channel", start, end),
        ]
        body = "\n".join(lines)
        values = (
            start,
            end,
            moment,
            who,
            total,
            counts["queued"],
            counts["sent"],
            counts["failed"],
            counts["dead"],
            counts["suppressed"],
            body,
        )
        if existing is None:
            conn.execute(
                "INSERT INTO digests (period, period_start, period_end, generated_at,"
                " generated_by, total_count, queued_count, sent_count, failed_count,"
                " dead_count, suppressed_count, body, created_at, created_by,"
                " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?)",
                (clean, *values, moment, who, moment, who),
            )
            action = "notify.digest.generate"
        else:
            conn.execute(
                "UPDATE digests SET period_start = ?, period_end = ?, generated_at = ?,"
                " generated_by = ?, total_count = ?, queued_count = ?, sent_count = ?,"
                " failed_count = ?, dead_count = ?, suppressed_count = ?, body = ?,"
                " updated_at = ?, updated_by = ? WHERE period = ?",
                (*values, moment, who, clean),
            )
            action = "notify.digest.replace"
        audit(conn, who, action, clean, {"total": total, **counts}, moment)
        row = fetch(conn, "digest", clean)
    return digest_view(row)


def get_digest(store: Store, period: str) -> dict[str, object]:
    clean, _, _ = period_bounds(period)
    with store.transaction() as conn:
        return digest_view(fetch(conn, "digest", clean))


_SORTS = {
    "period": "period",
    "period_start": "period_start",
    "generated_at": "generated_at",
    "total_count": "total_count",
}


def list_digests(
    store: Store,
    *,
    page: Page,
    sort: str = "period_start",
) -> dict[str, object]:
    """Paged digests, allow-list sort."""
    return filtered_page(
        store,
        table="digests",
        clauses=[],
        params=[],
        page=page,
        sort=sort,
        sorts=_SORTS,
        view=digest_view,
    )
