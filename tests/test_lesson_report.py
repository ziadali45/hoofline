"""Instructor pay rounding, lesson metrics, and health invariants."""

import pytest

from conftest import lesson_setup
from hoofline import lesson
from hoofline.errors import NotFoundError, ValidationError
from hoofline.observability import check_lessons, health_report
from hoofline.store import Store


def completed(store: Store, setup: dict[str, str], starts_at: str) -> dict[str, object]:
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
        yard_store,
        actor="jo",
        code="PRIVATE",
        name="Private",
        duration_min=45,
        price_cents=6000,
        max_riders=2,
        tax_bp=1000,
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


def test_pay_period_boundaries_and_status(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    completed(yard_store, setup, "2027-01-31T10:00:00Z")
    completed(yard_store, setup, "2027-02-01T10:00:00Z")
    booked = lesson.book_lesson(
        yard_store,
        actor="jo",
        type_code=setup["type"],
        instructor_ref=setup["instructor"],
        starts_at="2027-01-15T10:00:00Z",
        riders=[(setup["owner"], "Sam Reed", None)],
    )
    lesson.no_show_lesson(yard_store, actor="jo", ref=str(booked["ref"]))
    pay = lesson.instructor_pay(
        yard_store,
        instructor_ref=setup["instructor"],
        from_date="2027-01-31",
        to_date="2027-01-31",
    )
    # Inclusive both ends; booked/no-show lessons do not accrue pay.
    assert pay["lessons_completed"] == 1
    assert pay["pay_cents"] == 4500
    with pytest.raises(ValidationError, match="before from_date"):
        lesson.instructor_pay(
            yard_store,
            instructor_ref=setup["instructor"],
            from_date="2027-02-01",
            to_date="2027-01-01",
        )
    with pytest.raises(NotFoundError):
        lesson.instructor_pay(
            yard_store,
            instructor_ref="INS-XXXXXX",
            from_date="2027-01-01",
            to_date="2027-01-31",
        )


def test_metrics_and_health(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = lesson.sell_package(
        yard_store,
        actor="jo",
        owner_ref=setup["owner"],
        type_code=setup["type"],
        credits_total=4,
        expires_on="2027-06-30",
        price_cents=20000,
        today="2027-01-01",
    )
    completed(yard_store, setup, "2027-01-10T10:00:00Z")
    metrics = lesson.lesson_metrics(yard_store)
    assert metrics["instructors_active"] == 1
    assert metrics["lessons_by_status"] == {"completed": 1}
    assert metrics["credits_remaining"] == 4
    assert metrics["completed_total_cents"] == 6600
    assert metrics["overlapping_live_lessons"] == 0
    assert metrics["over_capacity_lessons"] == 0
    check = check_lessons(yard_store)
    assert check.status == "ok"
    report = health_report(yard_store)
    names = [entry["name"] for entry in report["checks"]]  # type: ignore[union-attr]
    assert "lessons" in names
    assert report["metrics"]["lessons"]["packages_total"] == 1  # type: ignore[index]
    assert package["credits_remaining"] == 4
