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


def test_list_arenas_filters_sort_and_page(yard_store: Store) -> None:
    arena_setup(yard_store)
    arena.add_arena(
        yard_store,
        actor="jo",
        name="Grass Field",
        surface="grass",
        indoor=False,
        capacity_horses=20,
    )
    page = arena.list_arenas(yard_store, page=Page(limit=1), sort="-capacity_horses")
    assert page["total"] == 2
    assert page["has_more"] is True
    items = page["items"]
    assert isinstance(items, list)
    assert items[0]["name"] == "Grass Field"
    sand = arena.list_arenas(yard_store, page=Page(), surface="sand")
    assert sand["total"] == 1
    with pytest.raises(ValidationError):
        arena.list_arenas(yard_store, page=Page(), sort="bogus")
    with pytest.raises(NotFoundError):
        arena.get_arena(yard_store, "ARE-NOPE99")


def test_arena_status_transitions(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    ref = refs["arena"]
    moved = arena.set_arena_status(yard_store, actor="jo", ref=ref, status="maintenance")
    assert moved["status"] == "maintenance"
    with pytest.raises(ConflictError):
        arena.set_arena_status(yard_store, actor="jo", ref=ref, status="maintenance")
    assert arena.set_arena_status(yard_store, actor="jo", ref=ref, status="active")
    retired = arena.set_arena_status(yard_store, actor="jo", ref=ref, status="retired")
    assert retired["status"] == "retired"
    with pytest.raises(ConflictError) as exc:
        arena.set_arena_status(yard_store, actor="jo", ref=ref, status="active")
    assert "retired -> active" in str(exc.value.detail)
    with pytest.raises(ValidationError):
        arena.set_arena_status(yard_store, actor="jo", ref=ref, status="open")


def test_rates_upsert_list_and_retired_guard(yard_store: Store) -> None:
    refs = arena_setup(yard_store)
    rates = arena.list_arena_rates(yard_store, page=Page(), arena_ref=refs["arena"])
    assert rates["total"] == 4
    updated = arena.set_arena_rate(
        yard_store,
        actor="jo",
        arena_ref=refs["arena"],
        purpose="schooling",
        hourly_cents=2500,
        tax_bp=2000,
    )
    assert updated["hourly_cents"] == 2500
    assert updated["tax_bp"] == 2000
    only = arena.list_arena_rates(yard_store, page=Page(), purpose="schooling")
    assert only["total"] == 1
    with pytest.raises(ValidationError):
        arena.set_arena_rate(
            yard_store,
            actor="jo",
            arena_ref=refs["arena"],
            purpose="schooling",
            hourly_cents=-1,
            tax_bp=0,
        )
    arena.set_arena_status(yard_store, actor="jo", ref=refs["arena"], status="retired")
    with pytest.raises(ConflictError):
        arena.set_arena_rate(
            yard_store,
            actor="jo",
            arena_ref=refs["arena"],
            purpose="event",
            hourly_cents=100,
            tax_bp=0,
        )
