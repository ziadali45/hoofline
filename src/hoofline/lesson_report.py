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
