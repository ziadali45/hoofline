"""Leave requests: overlap, decisions, assignment interaction."""

from __future__ import annotations

import pytest
from conftest import rota_setup

from hoofline import rota
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def request(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "mgr",
        "staff_ref": refs["jo"],
        "from_date": "2026-02-02",
        "to_date": "2026-02-06",
        "kind": "annual",
    }
    args.update(over)
    return rota.request_leave(store, **args)  # type: ignore[arg-type]


def test_request_and_approve_leave(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    leave = request(yard_store, refs, reason="family trip")
    assert str(leave["ref"]).startswith("LVE-")
    assert leave["days"] == 5
    assert leave["status"] == "requested"
    approved = rota.decide_leave(yard_store, actor="ana", ref=str(leave["ref"]), status="approved")
    assert approved["status"] == "approved"
    assert approved["decided_by"] == "ana"
    cancelled = rota.decide_leave(
        yard_store, actor="ana", ref=str(leave["ref"]), status="cancelled", reason="plans changed"
    )
    assert cancelled["cancel_reason"] == "plans changed"
    with pytest.raises(ConflictError, match="cannot move"):
        rota.decide_leave(yard_store, actor="ana", ref=str(leave["ref"]), status="approved")


def test_leave_overlap_rejected(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    request(yard_store, refs)
    with pytest.raises(ConflictError, match="overlaps"):
        request(yard_store, refs, from_date="2026-02-06", to_date="2026-02-10")
    # Another staff member may take the same dates.
    other = request(yard_store, refs, staff_ref=refs["ana"])
    assert other["status"] == "requested"
    # Declined leave frees the window again.
    rota.decide_leave(yard_store, actor="mgr", ref=str(other["ref"]), status="declined")
    again = request(yard_store, refs, staff_ref=refs["ana"], kind="sick")
    assert again["kind"] == "sick"
