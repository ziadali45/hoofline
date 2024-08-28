"""Instructor pay rounding, lesson metrics, and health invariants."""

import pytest
from conftest import lesson_setup

from hoofline import lesson
from hoofline.errors import NotFoundError, ValidationError
from hoofline.observability import check_lessons, health_report
from hoofline.store import Store


def completed(
    store: Store, setup: dict[str, str], starts_at: str
) -> dict[str, object]:
    booked = lesson.book_lesson(
        store,
        actor="jo",
        type_code=setup["type"],
        instructor_ref=setup["instructor"],
        starts_at=starts_at,
        riders=[(setup["owner"], "Sam Reed", setup["horse"])],
    )
    return lesson.complete_lesson(store, actor="jo", ref=str(booked["ref"]))


def test_pay_rounds_half_up_per_lesson(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    # 45-minute type at 4501 cents/hour: 4501*45/60 = 3375.75 -> 3376.
    lesson.set_lesson_type(
        yard_store, actor="jo", code="PRIVATE", name="Private", duration_min=45,
        price_cents=6000, max_riders=2, tax_bp=1000,
    )
    instructor = lesson.add_instructor(
        yard_store, actor="jo", name="Alex Kim", qualifications=None, hourly_cents=4501
    )
    setup = {**setup, "instructor": str(instructor["ref"])}
    completed(yard_store, setup, "2027-01-10T10:00:00Z")
    completed(yard_store, setup, "2027-01-11T10:00:00Z")
    pay = lesson.instructor_pay(
        yard_store,
        instructor_ref=setup["instructor"],
        from_date="2027-01-01",
        to_date="2027-01-31",
    )
    assert pay["lessons_completed"] == 2
    assert pay["minutes"] == 90
    assert pay["pay_cents"] == 2 * 3376
    lessons = pay["lessons"]
    assert isinstance(lessons, list)
    assert [entry["pay_cents"] for entry in lessons] == [3376, 3376]
