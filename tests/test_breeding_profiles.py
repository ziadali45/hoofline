"""Breeding profiles: enrolment, status changes, validation."""

from __future__ import annotations

import pytest

from conftest import make_horse, make_owner
from hoofline import breeding
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _enrol(store: Store, horse_ref: str, role: str = "mare", **kw: object) -> dict:
    args: dict[str, object] = {
        "actor": "jo",
        "horse_ref": horse_ref,
        "role": role,
        "stud_fee_cents": kw.pop("stud_fee_cents", 0),
        "season_cap": kw.pop("season_cap", None),
    }
    args.update(kw)
    return breeding.add_profile(store, **args)  # type: ignore[arg-type]


def test_enrol_mare(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store, name="Luna", sex="mare")
    profile = _enrol(yard_store, str(horse["ref"]))
    assert profile["role"] == "mare"
    assert profile["status"] == "active"
    assert profile["stud_fee_cents"] == 0


def test_enrol_stallion_with_fee(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store, name="Storm", sex="stallion")
    profile = _enrol(
        yard_store,
        str(horse["ref"]),
        role="stallion",
        stud_fee_cents=50000,
        season_cap=10,
    )
    assert profile["role"] == "stallion"
    assert profile["stud_fee_cents"] == 50000
    assert profile["season_cap"] == 10


def test_mare_rejects_stud_fee(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store, name="Bella", sex="mare")
    with pytest.raises(ConflictError, match="mares carry no stud fee"):
        _enrol(yard_store, str(horse["ref"]), stud_fee_cents=1000)


def test_duplicate_profile_rejected(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store, name="Luna", sex="mare")
    _enrol(yard_store, str(horse["ref"]))
    with pytest.raises(ConflictError, match="already has a breeding profile"):
        _enrol(yard_store, str(horse["ref"]))


def test_list_profiles(yard_store: Store) -> None:
    make_owner(yard_store)
    for name in ("A", "B", "C"):
        h = make_horse(yard_store, name=name, sex="mare")
        _enrol(yard_store, str(h["ref"]))
    page = breeding.list_profiles(yard_store, page=Page(limit=100))
    assert len(page["items"]) == 3


def test_get_profile(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store, name="Luna", sex="mare")
    created = _enrol(yard_store, str(horse["ref"]))
    fetched = breeding.get_profile(yard_store, ref=str(created["ref"]))
    assert fetched["ref"] == created["ref"]


def test_availability_window_order(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store, name="Luna", sex="mare")
    with pytest.raises(ValidationError, match="available_to must not precede"):
        _enrol(
            yard_store,
            str(horse["ref"]),
            available_from="2026-06-01",
            available_to="2026-01-01",
        )
