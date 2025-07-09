"""Tack assignments: assign/unassign, owner rule, history, blocks."""

from __future__ import annotations

import pytest
from tests.tack_fixtures import make_item, tack_setup

from hoofline import tack_assignments, tack_items
from hoofline.errors import ConflictError
from hoofline.records import Page
from hoofline.store import Store


def test_assign_and_unassign_round_trip(yard_store: Store) -> None:
    refs = tack_setup(yard_store)
    ref = str(make_item(yard_store)["ref"])
    assigned = tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                            horse_ref=refs["horse"], from_date="2026-02-01")
    assert assigned["status"] == "in_use"
    current = tack_assignments.current_assignment(yard_store, ref)
    assert current is not None and current["horse_ref"] == refs["horse"]
    assert current["active"] is True and current["to_date"] is None
    back = tack_assignments.unassign_item(yard_store, actor="jo", ref=ref, to_date="2026-02-01")
    assert back["status"] == "stored"
    assert tack_assignments.current_assignment(yard_store, ref) is None
    history = tack_assignments.list_assignments(yard_store, page=Page())
    assert history["total"] == 1
    assert history["items"][0]["to_date"] == "2026-02-01"  # type: ignore[index]


def test_double_assignment_blocked(yard_store: Store) -> None:
    refs = tack_setup(yard_store)
    ref = str(make_item(yard_store)["ref"])
    tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                 horse_ref=refs["horse"], from_date="2026-02-01")
    with pytest.raises(ConflictError, match="in_use item cannot be assigned"):
        tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                     horse_ref=refs["other_horse"], from_date="2026-02-02")
    with pytest.raises(ConflictError, match="unassign the item before"):
        tack_items.set_status(yard_store, actor="jo", ref=ref, status="repair")
    with pytest.raises(ConflictError, match="unassign the item before repair"):
        tack_items.set_condition(yard_store, actor="jo", ref=ref, condition="repair")


def test_repair_and_retired_cannot_be_assigned(yard_store: Store) -> None:
    refs = tack_setup(yard_store)
    repair = str(make_item(yard_store, condition="repair")["ref"])
    with pytest.raises(ConflictError, match="repair item cannot be assigned"):
        tack_assignments.assign_item(yard_store, actor="jo", ref=repair,
                                     horse_ref=refs["horse"], from_date="2026-02-01")
    retired = str(make_item(yard_store, name="Old rug", kind="rug")["ref"])
    tack_items.set_status(yard_store, actor="jo", ref=retired, status="retired")
    with pytest.raises(ConflictError, match="retired item cannot be assigned"):
        tack_assignments.assign_item(yard_store, actor="jo", ref=retired,
                                     horse_ref=refs["horse"], from_date="2026-02-01")


def test_owner_tack_only_for_that_owners_horses(yard_store: Store) -> None:
    refs = tack_setup(yard_store)
    ref = str(make_item(yard_store, owner_ref=refs["owner"])["ref"])
    with pytest.raises(ConflictError, match="only fits that owner's horses"):
        tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                     horse_ref=refs["other_horse"], from_date="2026-02-01")
    ok = tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                      horse_ref=refs["horse"], from_date="2026-02-01")
    assert ok["status"] == "in_use"


def test_unassign_without_assignment_and_bad_dates(yard_store: Store) -> None:
    refs = tack_setup(yard_store)
    ref = str(make_item(yard_store)["ref"])
    with pytest.raises(ConflictError, match="no active assignment"):
        tack_assignments.unassign_item(yard_store, actor="jo", ref=ref, to_date="2026-02-01")
    tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                 horse_ref=refs["horse"], from_date="2026-02-10")
    with pytest.raises(ConflictError, match="to_date precedes from_date"):
        tack_assignments.unassign_item(yard_store, actor="jo", ref=ref, to_date="2026-02-09")


def test_history_filters_and_reassignment(yard_store: Store) -> None:
    refs = tack_setup(yard_store)
    ref = str(make_item(yard_store)["ref"])
    for horse, start, end in ((refs["horse"], "2026-01-01", "2026-01-20"),
                              (refs["other_horse"], "2026-02-01", None)):
        tack_assignments.assign_item(yard_store, actor="jo", ref=ref,
                                     horse_ref=horse, from_date=start)
        if end:
            tack_assignments.unassign_item(yard_store, actor="jo", ref=ref, to_date=end)
    active = tack_assignments.list_assignments(yard_store, page=Page(), active=True)
    assert active["total"] == 1
    assert active["items"][0]["horse_ref"] == refs["other_horse"]  # type: ignore[index]
    by_horse = tack_assignments.list_assignments(
        yard_store, page=Page(), horse_ref=refs["horse"])
    assert by_horse["total"] == 1
    by_item = tack_assignments.list_assignments(yard_store, page=Page(), item_ref=ref)
    assert by_item["total"] == 2
