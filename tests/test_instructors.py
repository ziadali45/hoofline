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
