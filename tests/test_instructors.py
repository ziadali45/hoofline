"""Instructors and lesson types: validation, lifecycle, listing."""

import pytest

from hoofline import lesson
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def add(store: Store, name: str = "Pat Lane", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "name": name,
        "qualifications": "BHS Stage 3",
        "hourly_cents": 4500,
    }
    args.update(over)
    return lesson.add_instructor(store, **args)  # type: ignore[arg-type]


def test_add_instructor_audited(yard_store: Store) -> None:
    instructor = add(yard_store)
    assert str(instructor["ref"]).startswith("INS-")
    assert instructor["status"] == "active"
    assert instructor["hourly_cents"] == 4500
    actions = [row["action"] for row in yard_store.query("SELECT action FROM audit_log")]
    assert actions == ["instructor.add"]
    assert lesson.get_instructor(yard_store, str(instructor["ref"])) == instructor


@pytest.mark.parametrize(
    "over",
    [
        {"actor": "  "},
        {"name": ""},
        {"hourly_cents": -1},
        {"hourly_cents": 45.5},
        {"hourly_cents": True},
        {"qualifications": "   "},
    ],
)
def test_add_instructor_rejects_bad_input(yard_store: Store, over: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        add(yard_store, **over)
    assert lesson.list_instructors(yard_store, page=Page())["total"] == 0


def test_instructor_status_transitions(yard_store: Store) -> None:
    ref = str(add(yard_store)["ref"])
    inactive = lesson.set_instructor_status(
        yard_store, actor="jo", ref=ref, status="inactive"
    )
    assert inactive["status"] == "inactive"
    with pytest.raises(ConflictError, match="inactive to inactive"):
        lesson.set_instructor_status(yard_store, actor="jo", ref=ref, status="inactive")
    active = lesson.set_instructor_status(yard_store, actor="jo", ref=ref, status="active")
    assert active["status"] == "active"
    with pytest.raises(ValidationError, match="status"):
        lesson.set_instructor_status(yard_store, actor="jo", ref=ref, status="retired")
    with pytest.raises(NotFoundError):
        lesson.get_instructor(yard_store, "INS-XXXXXX")


def test_list_instructors_filter_sort_page(yard_store: Store) -> None:
    add(yard_store, "Pat Lane")
    add(yard_store, "Alex Kim", hourly_cents=3000)
    third = add(yard_store, "Sam Ortiz", hourly_cents=6000)
    lesson.set_instructor_status(
        yard_store, actor="jo", ref=str(third["ref"]), status="inactive"
    )
    page = lesson.list_instructors(yard_store, page=Page(limit=2), sort="-hourly_cents")
    assert page["total"] == 3
    assert page["has_more"] is True
    items = page["items"]
    assert isinstance(items, list)
    assert [item["name"] for item in items] == ["Sam Ortiz", "Pat Lane"]
    inactive = lesson.list_instructors(yard_store, page=Page(), status="inactive")
    assert inactive["total"] == 1
    with pytest.raises(ValidationError, match="sort"):
        lesson.list_instructors(yard_store, page=Page(), sort="salary")


def set_type(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "code": "private",
        "name": "Private lesson",
        "duration_min": 45,
        "price_cents": 5005,
        "max_riders": 2,
        "tax_bp": 1000,
    }
    args.update(over)
    return lesson.set_lesson_type(store, **args)  # type: ignore[arg-type]


def test_set_lesson_type_normalizes_code_and_tax(yard_store: Store) -> None:
    created = set_type(yard_store)
    assert created["code"] == "PRIVATE"
    # 5005 * 1000bp = 500.5 -> 501 half-up, never banker's rounding.
    assert created["tax_cents"] == 501
    assert created["total_cents"] == 5506
    updated = set_type(yard_store, price_cents=7000)
    assert updated["id"] == created["id"]
    assert updated["price_cents"] == 7000
    assert lesson.list_lesson_types(yard_store, page=Page())["total"] == 1
    assert lesson.get_lesson_type(yard_store, "private")["price_cents"] == 7000


@pytest.mark.parametrize(
    "over",
    [
        {"code": "bad code!"},
        {"code": "X"},
        {"duration_min": 4},
        {"duration_min": 481},
        {"price_cents": -1},
        {"max_riders": 0},
        {"max_riders": 51},
        {"tax_bp": -1},
        {"tax_bp": 10001},
        {"actor": ""},
    ],
)
def test_set_lesson_type_rejects_bad_input(
    yard_store: Store, over: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        set_type(yard_store, **over)
    assert lesson.list_lesson_types(yard_store, page=Page())["total"] == 0
    with pytest.raises(NotFoundError):
        lesson.get_lesson_type(yard_store, "NOPE")
