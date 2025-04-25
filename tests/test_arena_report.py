"""Arena timetable, metrics, health, and the lesson arena link."""

from __future__ import annotations

import pytest
from conftest import arena_setup, lesson_setup
from test_arena_blocks_series import add_block, series
from test_arena_bookings import AT, book

from hoofline import arena, lesson
from hoofline.errors import ConflictError
from hoofline.records import Page
from hoofline.store import Store


def book_lesson(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "type_code": "PRIVATE",
        "instructor_ref": refs["instructor"],
        "starts_at": "2027-01-10T10:00:00Z",
        "riders": [(refs["owner"], "Sam Reed", refs["horse"])],
    }
    args.update(over)
    return lesson.book_lesson(store, **args)  # type: ignore[arg-type]


def test_lesson_arena_link_blocks_booking(yard_store: Store) -> None:
    refs = {**lesson_setup(yard_store), **arena_setup(yard_store)}
    # arena_setup made a second owner; lesson rider owner stays refs owner.
    taught = book_lesson(yard_store, refs, arena_ref=refs["arena"])
    assert taught["arena_ref"] == refs["arena"]
    with pytest.raises(ConflictError) as exc:
        book(yard_store, refs)
    assert str(taught["ref"]) in str(exc.value.detail)
    lesson.cancel_lesson(yard_store, actor="jo", ref=str(taught["ref"]))
    freed = book(yard_store, refs)
    assert freed["status"] == "held"


def test_booking_and_block_block_lesson(yard_store: Store) -> None:
    refs = {**lesson_setup(yard_store), **arena_setup(yard_store)}
    book(yard_store, refs, confirm=True)
    with pytest.raises(ConflictError):
        book_lesson(yard_store, refs, arena_ref=refs["arena"])
    add_block(
        yard_store,
        refs,
        starts_at="2027-01-10T13:00:00Z",
        ends_at="2027-01-10T15:00:00Z",
    )
    with pytest.raises(ConflictError):
        book_lesson(
            yard_store,
            refs,
            arena_ref=refs["arena"],
            starts_at="2027-01-10T13:30:00Z",
        )
    unlinked = book_lesson(yard_store, refs, starts_at="2027-01-10T13:30:00Z")
    assert unlinked["arena_ref"] is None


def test_lesson_arena_capacity(yard_store: Store) -> None:
    refs = {**lesson_setup(yard_store), **arena_setup(yard_store)}
    tiny = arena.add_arena(
        yard_store,
        actor="jo",
        name="Tiny",
        surface="sand",
        indoor=True,
        capacity_horses=1,
    )
    riders = [(refs["owner"], "Sam Reed", None), (refs["owner"], "Jo Reed", None)]
    with pytest.raises(ConflictError):
        book_lesson(yard_store, refs, arena_ref=str(tiny["ref"]), riders=riders)


def test_timetable_ordering_and_contents(yard_store: Store) -> None:
    refs = {**lesson_setup(yard_store), **arena_setup(yard_store)}
    book_lesson(yard_store, refs, arena_ref=refs["arena"], starts_at="2027-01-10T08:00:00Z")
    add_block(
        yard_store,
        refs,
        starts_at="2027-01-10T09:30:00Z",
        ends_at="2027-01-10T10:00:00Z",
    )
    book(
        yard_store,
        refs,
        confirm=True,
        starts_at="2027-01-10T10:00:00Z",
        ends_at="2027-01-10T11:00:00Z",
    )
    book(yard_store, refs, starts_at="2027-01-11T10:00:00Z", ends_at="2027-01-11T11:00:00Z")
    table = arena.timetable(yard_store, arena_ref=refs["arena"], on_date="2027-01-10", page=Page())
    assert table["total"] == 3
    items = table["items"]
    assert isinstance(items, list)
    assert [item["kind"] for item in items] == ["lesson", "block", "booking"]
    assert [item["starts_at"] for item in items] == sorted(item["starts_at"] for item in items)
    paged = arena.timetable(
        yard_store,
        arena_ref=refs["arena"],
        on_date="2027-01-10",
        page=Page(limit=2, offset=2),
    )
    assert paged["has_more"] is False
