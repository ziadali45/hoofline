"""Instructor pay accrual and lesson metrics/health invariants.

Pay accrues per completed lesson as
``round_half_up(hourly_cents_snapshot * duration_min / 60)``,
rounded per lesson (never on the period total), in USD cents.
"""

from __future__ import annotations

from hoofline.errors import ValidationError
from hoofline.lesson_common import fetch_ref, total
from hoofline.stock import round_half_up_div
from hoofline.store import Store
from hoofline.validation import parse_iso_date


def instructor_pay(
    store: Store, *, instructor_ref: str, from_date: str, to_date: str
) -> dict[str, object]:
    """Completed-lesson pay for one instructor over an inclusive period."""
    start = parse_iso_date(from_date, "from_date")
    end = parse_iso_date(to_date, "to_date")
    if end < start:
        raise ValidationError("to_date is before from_date", detail=f"{start}..{end}")
    with store.transaction() as conn:
        instructor = fetch_ref(conn, "instructor", instructor_ref)
        rows = conn.execute(
            "SELECT ref, starts_at, duration_min, instructor_hourly_cents FROM lessons"
            " WHERE instructor_id = ? AND status = 'completed'"
            " AND substr(starts_at, 1, 10) BETWEEN ? AND ? ORDER BY starts_at, id",
            (instructor["id"], start, end),
        ).fetchall()
    lessons = [
        {
            "ref": str(row[0]),
            "starts_at": str(row[1]),
            "duration_min": int(row[2]),
            "hourly_cents": int(row[3]),
            "pay_cents": round_half_up_div(int(row[3]) * int(row[2]), 60),
        }
        for row in rows
    ]
    return {
        "instructor_ref": str(instructor["ref"]),
        "instructor_name": str(instructor["name"]),
        "from_date": start,
        "to_date": end,
        "lessons_completed": len(lessons),
        "minutes": sum(int(str(lesson["duration_min"])) for lesson in lessons),
        "pay_cents": sum(int(str(lesson["pay_cents"])) for lesson in lessons),
        "lessons": lessons,
    }


def _sum(store: Store, sql: str) -> int:
    row = store.query_one(sql)
    return int(str(row["n"])) if row and row["n"] is not None else 0


def lesson_metrics(store: Store) -> dict[str, object]:
    """Aggregate lesson counters for health/metrics reporting."""
    by_status = {
        str(row["status"]): int(str(row["n"]))
        for row in store.query("SELECT status, COUNT(*) AS n FROM lessons GROUP BY status")
    }
    return {
        "instructors_active": total(store, "instructors WHERE status = 'active'"),
        "instructors_inactive": total(store, "instructors WHERE status = 'inactive'"),
        "lesson_types": total(store, "lesson_types"),
        "lessons_total": total(store, "lessons"),
        "lessons_by_status": by_status,
        "riders_total": total(store, "lesson_riders"),
        "packages_total": total(store, "lesson_packages"),
        "credits_remaining": _sum(
            store, "SELECT SUM(credits_total - credits_used) AS n FROM lesson_packages"
        ),
        "credits_reserved": total(
            store, "lessons WHERE credit_state = 'reserved'"
        ),
        "completed_total_cents": _sum(
            store,
            "SELECT SUM(price_cents + tax_cents) AS n FROM lessons"
            " WHERE status = 'completed'",
        ),
        "overlapping_live_lessons": _sum(
            store,
            "SELECT COUNT(*) AS n FROM lessons a JOIN lessons b"
            " ON a.id < b.id AND a.instructor_id = b.instructor_id"
            " AND a.status IN ('booked', 'completed')"
            " AND b.status IN ('booked', 'completed')"
            " AND a.starts_at < b.ends_at AND b.starts_at < a.ends_at",
        ),
        "over_capacity_lessons": _sum(
            store,
            "SELECT COUNT(*) AS n FROM lessons l JOIN lesson_types t ON t.id = l.type_id"
            " WHERE (SELECT COUNT(*) FROM lesson_riders r WHERE r.lesson_id = l.id)"
            " > t.max_riders",
        ),
    }


def lesson_health(store: Store) -> dict[str, object]:
    """Invariant status/detail for the top-level health report."""
    metrics = lesson_metrics(store)
    broken = int(str(metrics["overlapping_live_lessons"])) + int(
        str(metrics["over_capacity_lessons"])
    )
    if broken:
        return {"status": "error", "detail": f"{broken} lesson invariant violations"}
    return {
        "status": "ok",
        "detail": (
            f"{metrics['instructors_active']} active instructors, "
            f"{metrics['lessons_total']} lessons, "
            f"{metrics['credits_remaining']} package credits remaining"
        ),
    }
