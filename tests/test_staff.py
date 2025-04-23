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


def test_list_staff_filters_and_sort(yard_store: Store) -> None:
    make_staff(yard_store, "Jo Hart")
    make_staff(yard_store, "Ana Ruiz", role="manager")
    page = rota.list_staff(yard_store, page=Page(limit=10), role="manager")
    assert page["total"] == 1
    items = page["items"]
    assert isinstance(items, list) and items[0]["name"] == "Ana Ruiz"
    with pytest.raises(ValidationError):
        rota.list_staff(yard_store, page=Page(), sort="salary")
    with pytest.raises(ValidationError):
        rota.list_staff(yard_store, page=Page(), status="retired")


def test_staff_update_and_lifecycle_audited(yard_store: Store) -> None:
    staff = make_staff(yard_store)
    ref = str(staff["ref"])
    updated = rota.update_staff(
        yard_store,
        actor="mgr",
        ref=ref,
        name="Jo Hartley",
        role="yard_hand",
        hourly_cents=2000,
        max_hours_week_x100=4000,
    )
    assert updated["name"] == "Jo Hartley" and updated["hourly_cents"] == 2000
    inactive = rota.set_staff_status(yard_store, actor="mgr", ref=ref, status="inactive")
    assert inactive["status"] == "inactive"
    with pytest.raises(ConflictError):
        rota.set_staff_status(yard_store, actor="mgr", ref=ref, status="inactive")
    rota.set_staff_status(yard_store, actor="mgr", ref=ref, status="active")
    actions = [
        row["action"]
        for row in yard_store.query(
            "SELECT action FROM audit_log WHERE entity_id = ? ORDER BY id", (ref,)
        )
    ]
    assert actions == ["staff.add", "staff.update", "staff.inactive", "staff.active"]
    with pytest.raises(NotFoundError):
        rota.get_staff(yard_store, "STF-XXXXXX")
