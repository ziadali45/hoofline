"""Swaps and absences: replacement rules, audit, terminal states."""

from __future__ import annotations

import pytest

from conftest import rota_assign as _assign
from conftest import rota_setup
from hoofline import rota
from hoofline.errors import ConflictError
from hoofline.store import Store


def test_swap_creates_replacement_and_audits_both(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    original = _assign(yard_store, refs)
    swapped = rota.swap_assignment(
        yard_store, actor="mgr", ref=str(original["ref"]), staff_ref=refs["ana"], reason="Jo is ill"
    )
    assert swapped["staff_ref"] == refs["ana"]
    assert swapped["status"] == "planned"
    assert swapped["swapped_from_id"] == original["id"]
    assert swapped["hourly_cents"] == 3000  # replacement's own rate
    assert rota.get_assignment(yard_store, str(original["ref"]))["status"] == "swapped"
    actions = [
        row["action"]
        for row in yard_store.query(
            "SELECT action FROM audit_log WHERE action LIKE 'rota.swap%' ORDER BY id"
        )
    ]
    assert actions == ["rota.swap_out", "rota.swap_in"]
    with pytest.raises(ConflictError, match="cannot move"):
        rota.swap_assignment(yard_store, actor="mgr", ref=str(original["ref"]),
                             staff_ref=refs["ana"], reason="again")


def test_swap_revalidates_replacement(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    original = _assign(yard_store, refs)
    _assign(yard_store, refs, staff_ref=refs["ana"], shift_code="LATE")
    # Ana's LATE shift touches the EARLY window: rest rule blocks swap.
    with pytest.raises(ConflictError, match="11 hours rest"):
        rota.swap_assignment(yard_store, actor="mgr", ref=str(original["ref"]),
                             staff_ref=refs["ana"], reason="cover")
    assert rota.get_assignment(yard_store, str(original["ref"]))["status"] == "planned"
    with pytest.raises(ConflictError, match="already assigned"):
        rota.swap_assignment(yard_store, actor="mgr", ref=str(original["ref"]),
                             staff_ref=refs["jo"], reason="self")


def test_mark_absent_terminal_and_unpaid(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    original = _assign(yard_store, refs)
    absent = rota.mark_absent(
        yard_store, actor="mgr", ref=str(original["ref"]), reason="sick"
    )
    assert absent["status"] == "absent"
    assert absent["absent_reason"] == "sick"
    with pytest.raises(ConflictError, match="cannot move"):
        rota.mark_absent(yard_store, actor="mgr", ref=str(original["ref"]))
    # Absent minutes no longer count against the weekly cap or rest.
    week = rota.rota_week(yard_store, staff_ref=refs["jo"], date="2026-01-05")
    assert week["assigned_minutes"] == 0
    replacement = _assign(yard_store, refs)
    assert replacement["status"] == "planned"
