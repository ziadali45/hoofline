"""Swaps and absences: replacement rules, audit, terminal states."""

from __future__ import annotations

import pytest
from conftest import rota_setup

from hoofline import rota
from hoofline.errors import ConflictError
from hoofline.store import Store


def _assign(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "mgr", "staff_ref": refs["jo"], "shift_code": "EARLY", "date": "2026-01-05",
    }
    args.update(over)
    return rota.assign_staff(store, **args)  # type: ignore[arg-type]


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
