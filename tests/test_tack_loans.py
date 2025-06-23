"""Tack loans: round-trip, double loan, repair block, overdue."""

from __future__ import annotations

import pytest
from tests.tack_fixtures import make_item, tack_setup

from hoofline import tack_assignments, tack_loans
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def loan(store: Store, ref: str, **over: str) -> dict[str, object]:
    args = {"borrower": "Ana", "due_on": "2026-02-01", "out_at": "2026-01-20T09:00:00Z"}
    return tack_loans.loan_item(store, actor="jo", ref=ref, **{**args, **over})


def test_loan_return_round_trip_and_late_flag(yard_store: Store) -> None:
    ref = str(make_item(yard_store)["ref"])
    assert loan(yard_store, ref, borrower="Riverdale PC")["overdue"] is False
    back = tack_loans.return_loan(yard_store, actor="jo", ref=ref,
                                  returned_at="2026-02-03T10:00:00Z")
    assert back["active"] is False and back["overdue"] is True
    again = loan(yard_store, ref, due_on="2026-03-01", out_at="2026-02-10T09:00:00Z")
    assert again["active"] is True


def test_double_loan_and_repair_block(yard_store: Store) -> None:
    loan(yard_store, ref := str(make_item(yard_store)["ref"]))
    with pytest.raises(ConflictError, match="already on loan"):
        loan(yard_store, ref, borrower="Sam", due_on="2026-02-02", out_at="2026-01-21T09:00:00Z")
    with pytest.raises(ConflictError, match="repair item cannot be loaned"):
        loan(yard_store, str(make_item(yard_store, condition="repair")["ref"]))


def test_assigned_cannot_loan_and_return_errors(yard_store: Store) -> None:
    refs, ref = tack_setup(yard_store), str(make_item(yard_store)["ref"])
    with pytest.raises(ConflictError, match="no active loan"):
        tack_loans.return_loan(yard_store, actor="jo", ref=ref)
    tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                 horse_ref=refs["horse"], from_date="2026-01-01")
    with pytest.raises(ConflictError, match="in_use item cannot be loaned"):
        loan(yard_store, ref)
    with pytest.raises(ValidationError, match="must not precede"):
        loan(yard_store, str(make_item(yard_store, name="Spare")["ref"]), due_on="2026-01-19")


def test_loan_overdue_boundary_and_list(yard_store: Store) -> None:
    loan(yard_store, str(make_item(yard_store)["ref"]))
    page = Page(limit=10, offset=0)
    due = tack_loans.list_loans(yard_store, page=page, today="2026-02-01")
    assert due["items"][0]["overdue"] is False  # type: ignore[index]
    late = tack_loans.list_loans(yard_store, page=page, today="2026-02-02", overdue_only=True)
    assert late["total"] == 1 and late["items"][0]["overdue"] is True  # type: ignore[index]
