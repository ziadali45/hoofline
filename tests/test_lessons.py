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
        yard_store,
        actor="jo",
        code="PRIVATE",
        name="Private",
        duration_min=30,
        price_cents=9900,
        max_riders=2,
        tax_bp=2000,
    )
    shown = lesson.get_lesson(yard_store, str(booked["ref"]))
    assert (shown["price_cents"], shown["duration_min"]) == (6000, 60)
    actions = [r["action"] for r in yard_store.query("SELECT action FROM audit_log")]
    assert "lesson.book" in actions


def test_instructor_overlap_half_open(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    book(yard_store, setup)
    with pytest.raises(ConflictError, match="instructor"):
        book(yard_store, setup, starts_at="2027-01-10T10:59:00Z")
    # Touching endpoints do not conflict.
    later = book(yard_store, setup, starts_at="2027-01-10T11:00:00Z")
    assert later["starts_at"] == "2027-01-10T11:00:00Z"
    earlier = book(yard_store, setup, starts_at="2027-01-10T09:00:00Z")
    assert earlier["ends_at"] == START


def test_horse_overlap_via_rider_and_lesson_horse(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    other_instructor = lesson.add_instructor(
        yard_store, actor="jo", name="Alex Kim", qualifications=None, hourly_cents=3000
    )
    book(yard_store, setup)
    with pytest.raises(ConflictError, match="horse"):
        book(
            yard_store,
            setup,
            instructor_ref=str(other_instructor["ref"]),
            starts_at="2027-01-10T10:30:00Z",
        )
    # A cancelled lesson frees both instructor and horse.
    booked = lesson.list_lessons(yard_store, page=Page())["items"]
    assert isinstance(booked, list)
    lesson.cancel_lesson(
        yard_store, actor="jo", ref=str(booked[0]["ref"]), at="2027-01-01T10:00:00Z"
    )
    rebooked = book(yard_store, setup)
    assert rebooked["status"] == "booked"


def test_rider_capacity_and_duplicates(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    owner2 = make_owner(yard_store, "Alex Kim")
    owner3 = make_owner(yard_store, "Sam Ortiz")
    riders = [
        (setup["owner"], "Sam Reed", None),
        (str(owner2["ref"]), "Alex Kim", None),
        (str(owner3["ref"]), "Sam Ortiz", None),
    ]
    with pytest.raises(ConflictError, match="capacity"):
        book(yard_store, setup, riders=riders)
    with pytest.raises(ConflictError, match="duplicate rider"):
        book(yard_store, setup, riders=[riders[0], riders[0]])
    with pytest.raises(ValidationError, match="at least one rider"):
        book(yard_store, setup, riders=[])
    assert lesson.list_lessons(yard_store, page=Page())["total"] == 0


def test_add_rider_capacity_in_transaction(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    booked = book(yard_store, setup)
    owner2 = make_owner(yard_store, "Alex Kim")
    owner3 = make_owner(yard_store, "Sam Ortiz")
    with pytest.raises(ConflictError, match="duplicate rider"):
        lesson.add_rider(
            yard_store,
            actor="jo",
            ref=str(booked["ref"]),
            owner_ref=setup["owner"],
            rider_name="Sam Reed",
        )
    updated = lesson.add_rider(
        yard_store,
        actor="jo",
        ref=str(booked["ref"]),
        owner_ref=str(owner2["ref"]),
        rider_name="Alex Kim",
    )
    assert updated["rider_count"] == 2
    with pytest.raises(ConflictError, match="capacity"):
        lesson.add_rider(
            yard_store,
            actor="jo",
            ref=str(booked["ref"]),
            owner_ref=str(owner3["ref"]),
            rider_name="Sam Ortiz",
        )
    lesson.complete_lesson(yard_store, actor="jo", ref=str(booked["ref"]))
    with pytest.raises(ConflictError, match="completed"):
        lesson.add_rider(
            yard_store,
            actor="jo",
            ref=str(booked["ref"]),
            owner_ref=str(owner3["ref"]),
            rider_name="Sam Ortiz",
        )


def test_booking_guards(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    with pytest.raises(ValidationError, match="actor"):
        book(yard_store, setup, actor=" ")
    with pytest.raises(ValidationError, match="timezone"):
        book(yard_store, setup, starts_at="2027-01-10T10:00:00")
    with pytest.raises(NotFoundError, match="instructor"):
        book(yard_store, setup, instructor_ref="INS-XXXXXX")
    with pytest.raises(NotFoundError, match="owner"):
        book(yard_store, setup, riders=[("OWN-XXXXXX", "Ghost", None)])
    lesson.set_instructor_status(yard_store, actor="jo", ref=setup["instructor"], status="inactive")
    with pytest.raises(ConflictError, match="not active"):
        book(yard_store, setup)


def test_retired_horse_and_archived_owner_blocked(yard_store: Store) -> None:
    from hoofline.horses import transition_horse
    from hoofline.owners import transition_owner

    setup = lesson_setup(yard_store)
    transition_horse(yard_store, setup["horse"], actor="jo", to_status="retired")
    with pytest.raises(ConflictError, match="retired horse"):
        book(yard_store, setup)
    other_horse = make_horse(yard_store, "Basil")
    transition_owner(yard_store, actor="jo", ref=setup["owner"], to_status="archived")
    with pytest.raises(ConflictError, match="archived owner"):
        book(
            yard_store,
            setup,
            riders=[(setup["owner"], "Sam Reed", str(other_horse["ref"]))],
        )


def test_lifecycle_terminal_and_notes(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    booked = book(yard_store, setup)
    completed = lesson.complete_lesson(
        yard_store, actor="jo", ref=str(booked["ref"]), at="2027-01-10T11:05:00Z"
    )
    assert completed["status"] == "completed"
    with pytest.raises(ConflictError, match="completed to cancelled"):
        lesson.cancel_lesson(yard_store, actor="jo", ref=str(booked["ref"]))
    with pytest.raises(ConflictError, match="completed to no_show"):
        lesson.no_show_lesson(yard_store, actor="jo", ref=str(booked["ref"]))
    noted = lesson.note_lesson(
        yard_store, actor="jo", ref=str(booked["ref"]), notes="Worked on canter."
    )
    assert noted["notes"] == "Worked on canter."
    assert noted["status"] == "completed"
    with pytest.raises(ValidationError, match="notes"):
        lesson.note_lesson(yard_store, actor="jo", ref=str(booked["ref"]), notes=" ")


def test_list_lessons_filters_and_sort(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    first = book(yard_store, setup)
    book(yard_store, setup, starts_at="2027-01-11T10:00:00Z")
    lesson.complete_lesson(yard_store, actor="jo", ref=str(first["ref"]))
    page = lesson.list_lessons(yard_store, page=Page(limit=1), sort="-starts_at")
    assert page["total"] == 2
    assert page["has_more"] is True
    completed = lesson.list_lessons(yard_store, page=Page(), status="completed")
    assert completed["total"] == 1
    by_instructor = lesson.list_lessons(yard_store, page=Page(), instructor_ref=setup["instructor"])
    assert by_instructor["total"] == 2
    nobody = lesson.list_lessons(yard_store, page=Page(), instructor_ref="INS-XXXXXX")
    assert nobody["total"] == 0
    with pytest.raises(ValidationError, match="sort"):
        lesson.list_lessons(yard_store, page=Page(), sort="price")
    with pytest.raises(NotFoundError):
        lesson.get_lesson(yard_store, "LES-XXXXXX")
