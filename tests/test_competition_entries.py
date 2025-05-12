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


def test_passport_must_cover_competition_end(yard_store: Store) -> None:
    setup = open_show(yard_store)
    with pytest.raises(ConflictError, match="no passport"):
        enter(yard_store, setup, eligible_horse(yard_store, passport_expires=None))
    expiring = eligible_horse(yard_store, "Bella", passport_expires="2027-05-10")
    with pytest.raises(ConflictError, match="expires before"):
        enter(yard_store, setup, expiring)
    exact = eligible_horse(yard_store, "Clover", passport_expires="2027-05-11")
    assert enter(yard_store, setup, exact)["status"] == "entered"


def test_vaccination_must_be_current_on_start(yard_store: Store) -> None:
    setup = open_show(yard_store)
    with pytest.raises(ConflictError, match="no active vaccination"):
        enter(yard_store, setup, eligible_horse(yard_store, vacc_last_on=None))
    stale = eligible_horse(yard_store, "Bella", vacc_last_on="2026-05-09")
    with pytest.raises(ConflictError, match="not current"):
        enter(yard_store, setup, stale)
    due_on_start = eligible_horse(yard_store, "Clover", vacc_last_on="2026-05-10")
    assert enter(yard_store, setup, due_on_start)["status"] == "entered"


def test_capacity_and_duplicate_horse_are_hard_caps(yard_store: Store) -> None:
    setup = open_show(yard_store, max_entries=1)
    horse = eligible_horse(yard_store)
    enter(yard_store, setup, horse)
    with pytest.raises(ConflictError, match="already entered"):
        enter(yard_store, setup, horse, rider="Other Rider")
    with pytest.raises(ConflictError, match="class is full"):
        enter(yard_store, setup, eligible_horse(yard_store, "Bella"))


@pytest.mark.parametrize(
    ("today", "bp", "refund", "fee_status"),
    [
        ("2027-04-20", 10000, 2501, "refunded"),
        (CLOSE, 10000, 2501, "refunded"),
        ("2027-05-02", 5000, 1251, "partially_refunded"),
        ("2027-05-09", 5000, 1251, "partially_refunded"),
        ("2027-05-10", 0, 0, "pending"),
        ("2027-05-12", 0, 0, "pending"),
    ],
)
def test_withdrawal_refund_tiers(
    yard_store: Store, today: str, bp: int, refund: int, fee_status: str
) -> None:
    setup = open_show(yard_store, fee_cents=2501)
    entry = enter(yard_store, setup, eligible_horse(yard_store))
    withdrawn = competition.withdraw_entry(
        yard_store, actor="jo", ref=str(entry["ref"]), today=today, reason="lame"
    )
    assert (withdrawn["refund_bp"], withdrawn["refund_cents"]) == (bp, refund)
    fee = competition.get_entry_fee(yard_store, entry_ref=str(entry["ref"]))
    assert (fee["refund_cents"], fee["status"]) == (refund, fee_status)
    with pytest.raises(ConflictError, match="withdrawn to withdrawn"):
        competition.withdraw_entry(yard_store, actor="jo", ref=str(entry["ref"]), today=today)


def test_withdrawal_frees_the_place(yard_store: Store) -> None:
    setup = open_show(yard_store, max_entries=1)
    entry = enter(yard_store, setup, eligible_horse(yard_store))
    competition.withdraw_entry(yard_store, actor="jo", ref=str(entry["ref"]), today="2027-04-20")
    replacement = enter(yard_store, setup, eligible_horse(yard_store, "Bella"))
    assert replacement["status"] == "entered"
    page = competition.list_entries(
        yard_store, page=Page(), competition_ref=setup["competition"], status="withdrawn"
    )
    assert page["total"] == 1


def test_cancel_refunds_live_entries_in_full(yard_store: Store) -> None:
    setup = open_show(yard_store, fee_cents=2500, max_entries=3)
    first = enter(yard_store, setup, eligible_horse(yard_store))
    enter(yard_store, setup, eligible_horse(yard_store, "Bella"))
    cancelled = competition.cancel_competition(
        yard_store,
        actor="jo",
        ref=setup["competition"],
        today="2027-05-05",
        reason="flooded arena",
    )
    assert (cancelled["status"], cancelled["entries_refunded"]) == ("cancelled", 2)
    shown = competition.get_entry(yard_store, str(first["ref"]))
    assert (shown["status"], shown["refund_cents"]) == ("withdrawn", 2500)
    fees = competition.competition_fees(yard_store, competition_ref=setup["competition"])
    assert (fees["gross_cents"], fees["refund_cents"], fees["net_cents"]) == (5000, 5000, 0)


def test_start_entry_requires_running_competition(yard_store: Store) -> None:
    setup = open_show(yard_store)
    entry = enter(yard_store, setup, eligible_horse(yard_store))
    with pytest.raises(ConflictError, match="not running"):
        competition.start_entry(yard_store, actor="jo", ref=str(entry["ref"]))
    for target, today in (("closed", None), ("running", "2027-05-10")):
        competition.transition_competition(
            yard_store, actor="jo", ref=setup["competition"], target=target, today=today
        )
    started = competition.start_entry(yard_store, actor="jo", ref=str(entry["ref"]))
    assert started["status"] == "started"
