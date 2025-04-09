"""Arena timetable, metrics, health, and the lesson arena link."""

from __future__ import annotations

import pytest

from conftest import arena_setup, lesson_setup
from hoofline import arena, lesson
from hoofline.errors import ConflictError
from hoofline.records import Page
from hoofline.store import Store
from test_arena_blocks_series import add_block, series
from test_arena_bookings import AT, book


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


def test_metrics_and_health_ok_then_warn(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    book(yard_store, refs, confirm=True)
    held = book(
        yard_store,
        refs,
        starts_at="2027-01-10T13:00:00Z",
        ends_at="2027-01-10T14:00:00Z",
    )
    add_block(
        yard_store,
        refs,
        starts_at="2027-01-10T15:00:00Z",
        ends_at="2027-01-10T16:00:00Z",
    )
    series(yard_store, refs, from_date="2027-02-01", to_date="2027-02-01")
    metrics = arena.arena_metrics(yard_store, at=AT)
    assert metrics["arenas_total"] == 1
    assert metrics["bookings_total"] == 3
    assert metrics["blocks_active"] == 1
    assert metrics["series_active"] == 1
    assert metrics["rates_total"] == 4
    assert metrics["confirmed_fee_cents"] == 3000 + 2000
    assert metrics["overlapping_live_bookings"] == 0
    assert arena.arena_health(yard_store, at=AT)["status"] == "ok"
    later = arena.arena_health(yard_store, at="2027-01-05T08:00:00Z")
    assert later["status"] == "warn"
    assert str(held["ref"]) not in str(later["detail"])


def test_health_error_on_planted_overlap(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    booking = book(yard_store, refs, confirm=True)
    stamp = "2027-01-01T08:00:00Z"
    with yard_store.transaction() as conn:
        row = conn.execute(
            "SELECT arena_id, owner_id FROM arena_bookings WHERE ref = ?",
            (booking["ref"],),
        ).fetchone()
        conn.execute(
            "INSERT INTO arena_bookings (ref, arena_id, owner_id, starts_at, ends_at,"
            " duration_min, purpose, riders_count, status, hourly_cents, fee_cents,"
            " tax_bp, tax_cents, created_at, created_by, updated_at, updated_by)"
            " VALUES ('ABK-PLANT1', ?, ?, '2027-01-10T10:30:00Z',"
            " '2027-01-10T11:30:00Z', 60, 'clinic', 9, 'confirmed', 5000, 5000,"
            " 500, 250, ?, 'plant', ?, 'plant')",
            (row[0], row[1], stamp, stamp),
        )
    metrics = arena.arena_metrics(yard_store, at=AT)
    assert metrics["overlapping_live_bookings"] == 1
    assert metrics["over_capacity_bookings"] == 1
    assert arena.arena_health(yard_store, at=AT)["status"] == "error"
