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


def test_assignment_inside_approved_leave_blocked(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    leave = request(yard_store, refs)
    rota.decide_leave(yard_store, actor="mgr", ref=str(leave["ref"]), status="approved")
    with pytest.raises(ConflictError, match="approved leave"):
        rota.assign_staff(
            yard_store,
            actor="mgr",
            staff_ref=refs["jo"],
            shift_code="EARLY",
            date="2026-02-04",
        )
    # Overnight starting the evening before leave ends inside it too.
    with pytest.raises(ConflictError, match="approved leave"):
        rota.assign_staff(
            yard_store,
            actor="mgr",
            staff_ref=refs["jo"],
            shift_code="NIGHT",
            date="2026-02-01",
        )
    ok = rota.assign_staff(
        yard_store,
        actor="mgr",
        staff_ref=refs["jo"],
        shift_code="EARLY",
        date="2026-02-09",
    )
    assert ok["status"] == "planned"


def test_approve_leave_with_live_assignment_blocked(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    rota.assign_staff(
        yard_store,
        actor="mgr",
        staff_ref=refs["jo"],
        shift_code="EARLY",
        date="2026-02-03",
    )
    leave = request(yard_store, refs)
    with pytest.raises(ConflictError, match="live assignment"):
        rota.decide_leave(yard_store, actor="mgr", ref=str(leave["ref"]), status="approved")
    assert rota.get_leave(yard_store, str(leave["ref"]))["status"] == "requested"


def test_leave_validation_and_list(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    with pytest.raises(ValidationError):
        request(yard_store, refs, from_date="2026-02-06", to_date="2026-02-02")
    with pytest.raises(ValidationError):
        request(yard_store, refs, kind="sabbatical")
    request(yard_store, refs)
    page = rota.list_leave(yard_store, page=Page(), staff_ref=refs["jo"], status="requested")
    assert page["total"] == 1
