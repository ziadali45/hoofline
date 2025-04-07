"""Entries: eligibility gates, capacity, snapshots, refunds."""

import pytest

from competition_fixtures import CLOSE, eligible_horse, enter, open_show
from hoofline import competition
from hoofline.errors import ConflictError
from hoofline.records import Page
from hoofline.store import Store


def test_entry_snapshots_fee_and_writes_fee_row(yard_store: Store) -> None:
    setup = open_show(yard_store, fee_cents=2500)
    entry = enter(yard_store, setup, eligible_horse(yard_store))
    assert str(entry["ref"]).startswith("ENT-")
    assert (entry["status"], entry["fee_cents"]) == ("entered", 2500)
    competition.set_class_fee(
        yard_store,
        actor="jo",
        competition_ref=setup["competition"],
        code="DRESSAGE",
        entry_fee_cents=9900,
    )
    shown = competition.get_entry(yard_store, str(entry["ref"]))
    assert shown["fee_cents"] == 2500
    assert shown["competition_ref"] == setup["competition"]
    fee = competition.get_entry_fee(yard_store, entry_ref=str(entry["ref"]))
    assert (fee["amount_cents"], fee["status"], fee["net_cents"]) == (2500, "pending", 2500)


def test_entry_on_close_date_allowed_day_after_refused(yard_store: Store) -> None:
    setup = open_show(yard_store)
    entry = enter(yard_store, setup, eligible_horse(yard_store), today=CLOSE)
    assert entry["entered_on"] == CLOSE
    with pytest.raises(ConflictError, match="entries have closed"):
        enter(yard_store, setup, eligible_horse(yard_store, "Bella"), today="2027-05-02")


def test_entry_requires_open_competition(yard_store: Store) -> None:
    setup = open_show(yard_store)
    competition.transition_competition(
        yard_store, actor="jo", ref=setup["competition"], target="closed"
    )
    with pytest.raises(ConflictError, match="not open"):
        enter(yard_store, setup, eligible_horse(yard_store))
