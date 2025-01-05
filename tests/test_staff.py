"""Staff members: validation, listing, lifecycle, audit."""

from __future__ import annotations

import pytest

from hoofline import rota
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def make_staff(store: Store, name: str = "Jo Hart", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "mgr",
        "name": name,
        "role": "groom",
        "hourly_cents": 1800,
        "max_hours_week_x100": 3750,
    }
    args.update(over)
    return rota.add_staff(store, **args)  # type: ignore[arg-type]


def test_add_staff_defaults_active_with_ref(yard_store: Store) -> None:
    staff = make_staff(yard_store)
    assert str(staff["ref"]).startswith("STF-")
    assert staff["status"] == "active"
    assert staff["hourly_cents"] == 1800
    assert staff["max_hours_week_x100"] == 3750
    assert rota.get_staff(yard_store, str(staff["ref"]))["name"] == "Jo Hart"


@pytest.mark.parametrize(
    "over",
    [
        {"name": "  "},
        {"role": "vet"},
        {"hourly_cents": -1},
        {"hourly_cents": 18.5},
        {"max_hours_week_x100": 0},
        {"max_hours_week_x100": 16801},
        {"actor": ""},
    ],
)
def test_add_staff_rejects_bad_fields(yard_store: Store, over: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_staff(yard_store, **over)
