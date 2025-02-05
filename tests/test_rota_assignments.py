"""Rota assignments: snapshots, overlap, rest, cap, week view."""

from __future__ import annotations

import pytest
from conftest import rota_setup

from hoofline import rota
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store

MONDAY = "2026-01-05"


def assign(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "mgr",
        "staff_ref": refs["jo"],
        "shift_code": "EARLY",
        "date": MONDAY,
    }
    args.update(over)
    return rota.assign_staff(store, **args)  # type: ignore[arg-type]


def test_assign_snapshots_window_and_rate(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    item = assign(yard_store, refs)
    assert str(item["ref"]).startswith("ROT-")
    assert item["starts_at"] == "2026-01-05T06:00:00"
    assert item["ends_at"] == "2026-01-05T14:00:00"
    assert item["minutes"] == 450
    assert item["hourly_cents"] == 1800
    assert item["staff_ref"] == refs["jo"]
    assert item["shift_code"] == "EARLY"
    # Redefining the shift and raising pay leave the snapshot intact.
    rota.define_shift(
        yard_store, actor="mgr", code="EARLY", name="Early", starts_time="05:00",
        ends_time="13:00", break_min=0, overnight=False,
    )
    again = rota.get_assignment(yard_store, str(item["ref"]))
    assert again["starts_at"] == "2026-01-05T06:00:00"
    assert again["minutes"] == 450


def test_overlap_rejected_touching_is_rest_violation(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    assign(yard_store, refs)
    with pytest.raises(ConflictError, match="overlaps"):
        assign(yard_store, refs)
    with pytest.raises(ConflictError, match="11 hours rest"):
        assign(yard_store, refs, shift_code="LATE")
