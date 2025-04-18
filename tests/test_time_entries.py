"""Time entries: clock flow, approval minutes, pay rounding."""

from __future__ import annotations

import pytest
from conftest import rota_assign, rota_setup

from hoofline import rota
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_clock_flow_and_approval_pay(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    item = rota_assign(yard_store, refs)
    ref = str(item["ref"])
    opened = rota.clock_in(yard_store, actor="jo", assignment_ref=ref, at="2026-01-05T06:00:00Z")
    assert opened["status"] == "open"
    assert opened["pay_cents"] is None
    with pytest.raises(ConflictError, match="already has"):
        rota.clock_in(yard_store, actor="jo", assignment_ref=ref, at="2026-01-05T06:05:00Z")
    closed = rota.clock_out(yard_store, actor="jo", assignment_ref=ref, at="2026-01-05T14:00:00Z")
    assert closed["status"] == "closed"
    assert closed["elapsed_minutes"] == 480
    assert rota.get_assignment(yard_store, ref)["status"] == "worked"
    approved = rota.approve_entry(yard_store, actor="ana", assignment_ref=ref)
    assert approved["approved_minutes"] == 450  # 480 elapsed - 30 break
    assert approved["approved_by"] == "ana"
    assert approved["pay_cents"] == 13500  # 450 min at 1800 cents/hour
    with pytest.raises(ConflictError, match="not closed"):
        rota.approve_entry(yard_store, actor="ana", assignment_ref=ref)


def test_clock_out_validation(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    ref = str(rota_assign(yard_store, refs)["ref"])
    with pytest.raises(ValidationError, match="whole minutes"):
        rota.clock_in(yard_store, actor="jo", assignment_ref=ref, at="2026-01-05T06:00:30Z")
    rota.clock_in(yard_store, actor="jo", assignment_ref=ref, at="2026-01-05T06:00:00Z")
    with pytest.raises(ValidationError, match="after clock_in"):
        rota.clock_out(yard_store, actor="jo", assignment_ref=ref, at="2026-01-05T06:00:00Z")
    with pytest.raises(ValidationError, match="unpaid break"):
        rota.clock_out(yard_store, actor="jo", assignment_ref=ref, at="2026-01-05T06:30:00Z")
    # Failed clock-outs leave the entry open.
    assert rota.get_entry(yard_store, ref)["status"] == "open"
