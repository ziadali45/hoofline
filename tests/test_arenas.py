"""Arenas and rates (migrations 50 and 54)."""

from __future__ import annotations

import pytest
from conftest import arena_setup

from hoofline import arena
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_add_arena_defaults_active_with_ref(yard_store: Store) -> None:
    created = arena.add_arena(
        yard_store,
        actor="jo",
        name="Outdoor",
        surface="all_weather",
        indoor=False,
        capacity_horses=12,
    )
    assert str(created["ref"]).startswith("ARE-")
    assert created["status"] == "active"
    assert created["indoor"] is False
    assert created["capacity_horses"] == 12
    assert arena.get_arena(yard_store, str(created["ref"]))["name"] == "Outdoor"


def test_add_arena_rejects_duplicate_name_and_bad_input(yard_store: Store) -> None:
    arena_setup(yard_store)
    with pytest.raises(ConflictError):
        arena.add_arena(
            yard_store,
            actor="jo",
            name="Indoor School",
            surface="sand",
            indoor=True,
            capacity_horses=4,
        )
    with pytest.raises(ValidationError):
        arena.add_arena(
            yard_store,
            actor="  ",
            name="X",
            surface="sand",
            indoor=True,
            capacity_horses=4,
        )
    with pytest.raises(ValidationError):
        arena.add_arena(
            yard_store,
            actor="jo",
            name="X",
            surface="mud",
            indoor=True,
            capacity_horses=4,
        )
    with pytest.raises(ValidationError):
        arena.add_arena(
            yard_store,
            actor="jo",
            name="X",
            surface="sand",
            indoor=1,
            capacity_horses=4,  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError):
        arena.add_arena(
            yard_store,
            actor="jo",
            name="X",
            surface="sand",
            indoor=True,
            capacity_horses=0,
        )
