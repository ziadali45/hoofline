"""Lesson booking: snapshots, overlap, capacity, lifecycle."""

import pytest
from conftest import lesson_setup, make_horse, make_owner

from hoofline import lesson
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store

START = "2027-01-10T10:00:00Z"


def book(store: Store, setup: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "type_code": setup["type"],
        "instructor_ref": setup["instructor"],
        "starts_at": START,
        "riders": [(setup["owner"], "Sam Reed", setup["horse"])],
    }
    args.update(over)
    return lesson.book_lesson(store, **args)  # type: ignore[arg-type]


def test_book_lesson_snapshots_price_tax_duration(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    booked = book(yard_store, setup)
    assert str(booked["ref"]).startswith("LES-")
    assert booked["status"] == "booked"
    assert booked["ends_at"] == "2027-01-10T11:00:00Z"
    assert (booked["price_cents"], booked["tax_cents"]) == (6000, 600)
    assert booked["total_cents"] == 6600
    assert booked["instructor_hourly_cents"] == 4500
    assert booked["credit_state"] == "none"
    assert booked["rider_count"] == 1
    riders = booked["riders"]
    assert isinstance(riders, list)
    assert riders[0]["owner_ref"] == setup["owner"]
    assert riders[0]["horse_ref"] == setup["horse"]
    # Later price changes never rewrite the booked lesson.
    lesson.set_lesson_type(
        yard_store, actor="jo", code="PRIVATE", name="Private", duration_min=30,
        price_cents=9900, max_riders=2, tax_bp=2000,
    )
    shown = lesson.get_lesson(yard_store, str(booked["ref"]))
    assert (shown["price_cents"], shown["duration_min"]) == (6000, 60)
    actions = [r["action"] for r in yard_store.query("SELECT action FROM audit_log")]
    assert "lesson.book" in actions
