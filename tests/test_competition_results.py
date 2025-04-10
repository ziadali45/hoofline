"""Results and fees: placings, ties, prizes, invoice link, metrics."""

import pytest

from competition_fixtures import eligible_horse, enter, open_show
from hoofline import competition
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
