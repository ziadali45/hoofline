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
