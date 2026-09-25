"""Farrier shoeing cycles: creation, validation, duplicate rejection."""

from __future__ import annotations

import pytest

from conftest import make_horse, make_owner
from hoofline.errors import ConflictError, ValidationError
from hoofline.farrier_cycles import add_cycle, fetch_cycle
from hoofline.professionals import add_professional
from hoofline.store import Store


def _farrier(store: Store) -> str:
    pro = add_professional(store, actor="jo", kind="farrier", name="Ian Smith")
    return str(pro["ref"])


def _default_cycle(store: Store, horse_ref: str, farrier_ref: str, **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "actor": "jo",
        "horse_ref": horse_ref,
        "professional_ref": farrier_ref,
        "shoe_kind": "full_set",
        "interval_days": 42,
        "starts_on": "2026-04-01",
    }
    defaults.update(overrides)
    return add_cycle(store, **defaults)  # type: ignore[arg-type]


def test_add_cycle(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store)
    farrier_ref = _farrier(yard_store)
    cycle = _default_cycle(yard_store, str(horse["ref"]), farrier_ref)
    assert cycle["shoe_kind"] == "full_set"
    assert cycle["status"] == "active"
    assert cycle["interval_days"] == 42


def test_duplicate_cycle_rejected(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store)
    farrier_ref = _farrier(yard_store)
    _default_cycle(yard_store, str(horse["ref"]), farrier_ref)
    with pytest.raises(ConflictError, match="already has a live shoeing cycle"):
        _default_cycle(
            yard_store,
            str(horse["ref"]),
            farrier_ref,
            shoe_kind="barefoot",
            interval_days=56,
            starts_on="2026-05-01",
        )


def test_due_before_start_rejected(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store)
    farrier_ref = _farrier(yard_store)
    with pytest.raises(ValidationError, match="next_due_on must follow"):
        _default_cycle(
            yard_store,
            str(horse["ref"]),
            farrier_ref,
            shoe_kind="corrective",
            interval_days=28,
            starts_on="2026-06-01",
            next_due_on="2026-05-01",
        )


def test_fetch_cycle(yard_store: Store) -> None:
    make_owner(yard_store)
    horse = make_horse(yard_store)
    farrier_ref = _farrier(yard_store)
    created = _default_cycle(yard_store, str(horse["ref"]), farrier_ref)
    with yard_store.transaction() as conn:
        fetched = fetch_cycle(conn, str(created["ref"]))
    assert fetched["ref"] == created["ref"]
    assert fetched["shoe_kind"] == "full_set"
