"""Results and fees: placings, ties, prizes, invoice link, metrics."""

import pytest

from competition_fixtures import eligible_horse, enter, open_show
from conftest import make_owner
from hoofline import billing, competition
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def running_show(store: Store, horses: int = 3) -> tuple[dict[str, str], list[str]]:
    setup = open_show(store, max_entries=10)
    refs = []
    for index in range(horses):
        entry = enter(store, setup, eligible_horse(store, f"Horse {index}"))
        refs.append(str(entry["ref"]))
    for target, today in (("closed", None), ("running", "2027-05-10")):
        competition.transition_competition(
            store, actor="jo", ref=setup["competition"], target=target, today=today
        )
    for ref in refs:
        competition.start_entry(store, actor="jo", ref=ref)
    return setup, refs


def record(store: Store, ref: str, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "entry_ref": ref,
        "outcome": "placed",
        "placing": 1,
        "score_x100": 6850,
        "prize_cents": 10000,
    }
    args.update(over)
    return competition.record_result(store, **args)  # type: ignore[arg-type]


def test_record_placed_result_moves_entry(yard_store: Store) -> None:
    setup, refs = running_show(yard_store, horses=1)
    result = record(yard_store, refs[0])
    assert (result["placing"], result["score_x100"], result["prize_cents"]) == (1, 6850, 10000)
    assert result["entry_status"] == "placed"
    assert competition.get_entry(yard_store, refs[0])["status"] == "placed"
    page = competition.list_results(yard_store, page=Page(), competition_ref=setup["competition"])
    assert page["total"] == 1
    with pytest.raises(ConflictError, match="placed to placed"):
        record(yard_store, refs[0])


def test_placing_unique_unless_both_tied(yard_store: Store) -> None:
    _, refs = running_show(yard_store, horses=3)
    record(yard_store, refs[0], placing=2, tied=True)
    with pytest.raises(ConflictError, match="placing already taken"):
        record(yard_store, refs[1], placing=2, tied=False)
    tied = record(yard_store, refs[1], placing=2, tied=True)
    assert tied["tied"] is True
    with pytest.raises(ConflictError, match="placing already taken"):
        record(yard_store, refs[2], placing=2, tied=False)


def test_placing_below_six_may_repeat(yard_store: Store) -> None:
    _, refs = running_show(yard_store, horses=2)
    record(yard_store, refs[0], placing=7)
    assert record(yard_store, refs[1], placing=7)["placing"] == 7


def test_eliminated_and_retired_carry_no_placing(yard_store: Store) -> None:
    _, refs = running_show(yard_store, horses=2)
    with pytest.raises(ValidationError, match="must not carry a placing"):
        record(yard_store, refs[0], outcome="eliminated", placing=3)
    gone = record(
        yard_store, refs[0], outcome="eliminated", placing=None, score_x100=None, prize_cents=0
    )
    assert gone["entry_status"] == "eliminated"
    retired = record(yard_store, refs[1], outcome="retired", placing=None, prize_cents=0)
    assert retired["placing"] is None
    with pytest.raises(ValidationError, match="requires a placing"):
        record(yard_store, refs[1], outcome="placed", placing=None)


def _invoice_for(store: Store, owner_ref: str) -> dict[str, object]:
    row = store.query_one("SELECT id FROM owners WHERE ref = ?", (owner_ref,))
    assert row is not None
    return billing.create_invoice(
        store,
        actor="jo",
        owner_id=int(str(row["id"])),
        period_start="2027-05-01",
        period_end="2027-06-01",
        lines=[billing.LineInput("ENTRY", "Competition entry", 100, 2500)],
    )


def test_link_entry_fee_to_owner_invoice(yard_store: Store) -> None:
    setup = open_show(yard_store)
    entry = enter(yard_store, setup, eligible_horse(yard_store))
    stranger = make_owner(yard_store, "Alex Kim")
    wrong = _invoice_for(yard_store, str(stranger["ref"]))
    with pytest.raises(ConflictError, match="different owner"):
        competition.link_entry_invoice(
            yard_store,
            actor="jo",
            entry_ref=str(entry["ref"]),
            invoice_ref=str(wrong["ref"]),
        )
    invoice = _invoice_for(yard_store, setup["owner"])
    linked = competition.link_entry_invoice(
        yard_store,
        actor="jo",
        entry_ref=str(entry["ref"]),
        invoice_ref=str(invoice["ref"]),
    )
    assert (linked["status"], linked["invoice_id"]) == ("invoiced", invoice["id"])
    fees = competition.competition_fees(yard_store, competition_ref=setup["competition"])
    classes = fees["classes"]
    assert isinstance(classes, list) and classes[0]["invoiced"] == 1


def test_metrics_and_health_counters(yard_store: Store) -> None:
    _, refs = running_show(yard_store, horses=2)
    record(yard_store, refs[0], placing=1, prize_cents=10000)
    metrics = competition.competition_metrics(yard_store)
    assert metrics["competitions_total"] == 1
    assert metrics["entries_total"] == 2
    assert metrics["fees_gross_cents"] == 5000
    assert metrics["prize_cents"] == 10000
    assert metrics["over_capacity_classes"] == 0
    health = competition.competition_health(yard_store)
    assert health["status"] == "ok"
    assert "1 competitions" in str(health["detail"])


def test_finish_requires_terminal_entries(yard_store: Store) -> None:
    setup, refs = running_show(yard_store, horses=1)
    with pytest.raises(ConflictError, match="await an outcome"):
        competition.transition_competition(
            yard_store, actor="jo", ref=setup["competition"], target="finished"
        )
    record(yard_store, refs[0])
    finished = competition.transition_competition(
        yard_store, actor="jo", ref=setup["competition"], target="finished"
    )
    assert finished["status"] == "finished"


def test_health_flags_fee_snapshot_drift(yard_store: Store) -> None:
    setup = open_show(yard_store)
    enter(yard_store, setup, eligible_horse(yard_store))
    with yard_store.transaction() as conn:
        conn.execute("UPDATE entry_fees SET amount_cents = amount_cents + 1")
    health = competition.competition_health(yard_store)
    assert health["status"] == "error"
    assert "1 competition invariant" in str(health["detail"])
