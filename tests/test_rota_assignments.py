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


def test_rest_rule_across_overnight(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    night = assign(yard_store, refs, shift_code="NIGHT")
    assert night["ends_at"] == "2026-01-06T06:00:00"
    assert night["minutes"] == 450
    with pytest.raises(ConflictError, match="11 hours rest"):
        assign(yard_store, refs, date="2026-01-06")
    # 11h after the 06:00 finish is 17:00; LATE starts 14:00, still short.
    with pytest.raises(ConflictError, match="11 hours rest"):
        assign(yard_store, refs, shift_code="LATE", date="2026-01-06")
    ok = assign(yard_store, refs, date="2026-01-07")
    assert ok["status"] == "planned"


def test_weekly_cap_boundary_and_overtime(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    for day in range(5, 10):  # Mon-Fri: 5 x 450 = 2250 = 37.5h cap exactly
        assign(yard_store, refs, date=f"2026-01-0{day}")
    with pytest.raises(ConflictError, match="weekly hours cap"):
        assign(yard_store, refs, date="2026-01-10")
    with pytest.raises(ValidationError, match="requires a reason"):
        assign(yard_store, refs, date="2026-01-10", overtime=True)
    extra = assign(
        yard_store, refs, date="2026-01-10", overtime=True,
        overtime_reason="foaling watch",
    )
    assert extra["overtime"] is True
    assert extra["overtime_reason"] == "foaling watch"
    with pytest.raises(ValidationError, match="not exceeded"):
        assign(
            yard_store, refs, staff_ref=refs["ana"], overtime=True,
            overtime_reason="cover",
        )


def test_week_view_and_list_filters(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    assign(yard_store, refs)
    assign(yard_store, refs, date="2026-01-07")
    assign(yard_store, refs, staff_ref=refs["ana"], shift_code="LATE")
    week = rota.rota_week(yard_store, staff_ref=refs["jo"], date="2026-01-08")
    assert week["week_start"] == "2026-01-05"
    assert week["week_end"] == "2026-01-11"
    assert week["assigned_minutes"] == 900
    assert week["cap_minutes_x100"] == 225000
    assert week["remaining_minutes_x100"] == 135000
    assert len(week["assignments"]) == 2  # type: ignore[arg-type]
    page = rota.list_assignments(yard_store, page=Page(), staff_ref=refs["ana"])
    assert page["total"] == 1
    ranged = rota.list_assignments(
        yard_store, page=Page(), from_date="2026-01-06", to_date="2026-01-31"
    )
    assert ranged["total"] == 1
    with pytest.raises(ValidationError):
        rota.list_assignments(yard_store, page=Page(), sort="salary")


def test_inactive_staff_or_shift_rejected(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    rota.set_staff_status(yard_store, actor="mgr", ref=refs["jo"], status="inactive")
    with pytest.raises(ConflictError, match="not active"):
        assign(yard_store, refs)
    rota.set_shift_status(yard_store, actor="mgr", code="EARLY", status="inactive")
    with pytest.raises(ConflictError, match="shift is not active"):
        assign(yard_store, refs, staff_ref=refs["ana"])
