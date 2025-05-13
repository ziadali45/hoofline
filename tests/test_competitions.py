"""Competitions and classes: dates, lifecycle, fee/capacity edits."""

import pytest

from competition_fixtures import CLOSE, ENDS, STARTS, make_competition, open_show
from hoofline import competition
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def test_create_competition_defaults_draft(yard_store: Store) -> None:
    comp = make_competition(yard_store)
    assert str(comp["ref"]).startswith("CMP-")
    assert comp["status"] == "draft"
    assert (comp["starts_on"], comp["ends_on"], comp["entries_close_on"]) == (STARTS, ENDS, CLOSE)
    assert competition.get_competition(yard_store, str(comp["ref"]))["name"] == "Spring Show"


@pytest.mark.parametrize(
    "over",
    [
        {"ends_on": "2027-05-09"},
        {"entries_close_on": "2027-05-11"},
        {"starts_on": "10/05/2027"},
        {"name": "  "},
        {"actor": ""},
    ],
)
def test_create_competition_rejects_bad_fields(yard_store: Store, over: dict) -> None:
    with pytest.raises(ValidationError):
        make_competition(yard_store, **over)


def test_list_competitions_filters_and_sort(yard_store: Store) -> None:
    make_competition(yard_store)
    make_competition(
        yard_store,
        name="Autumn Show",
        venue="Indoor",
        starts_on="2027-09-01",
        ends_on="2027-09-02",
        entries_close_on="2027-08-20",
    )
    page = competition.list_competitions(yard_store, page=Page(limit=10), sort="-starts_on")
    assert page["total"] == 2
    items = page["items"]
    assert isinstance(items, list)
    assert items[0]["name"] == "Autumn Show"
    indoor = competition.list_competitions(yard_store, page=Page(), venue="Indoor")
    assert indoor["total"] == 1
    with pytest.raises(ValidationError, match="sort must be"):
        competition.list_competitions(yard_store, page=Page(), sort="bogus")
    with pytest.raises(NotFoundError):
        competition.get_competition(yard_store, "CMP-NOPE99")


def move(store: Store, ref: str, target: str, today: str | None = None) -> dict[str, object]:
    return competition.transition_competition(
        store, actor="jo", ref=ref, target=target, today=today
    )


def test_open_requires_a_class(yard_store: Store) -> None:
    comp = make_competition(yard_store)
    with pytest.raises(ConflictError, match="no classes"):
        move(yard_store, str(comp["ref"]), "open")


def test_lifecycle_happy_path_and_illegal_moves(yard_store: Store) -> None:
    setup = open_show(yard_store)
    ref = setup["competition"]
    with pytest.raises(ConflictError, match="open to running"):
        move(yard_store, ref, "running", STARTS)
    assert move(yard_store, ref, "closed")["status"] == "closed"
    with pytest.raises(ConflictError, match="only run between"):
        move(yard_store, ref, "running", "2027-05-09")
    assert move(yard_store, ref, "running", STARTS)["status"] == "running"
    assert move(yard_store, ref, "finished")["status"] == "finished"
    with pytest.raises(ConflictError, match="finished to open"):
        move(yard_store, ref, "open")


def test_update_only_while_draft(yard_store: Store) -> None:
    comp = make_competition(yard_store)
    updated = competition.update_competition(
        yard_store,
        actor="jo",
        ref=str(comp["ref"]),
        name="Renamed",
        venue="Indoor",
        starts_on=STARTS,
        ends_on=ENDS,
        entries_close_on=CLOSE,
    )
    assert updated["name"] == "Renamed"
    setup = open_show(yard_store)
    with pytest.raises(ConflictError, match="only a draft"):
        competition.update_competition(
            yard_store,
            actor="jo",
            ref=setup["competition"],
            name="Late",
            venue="Indoor",
            starts_on=STARTS,
            ends_on=ENDS,
            entries_close_on=CLOSE,
        )


def test_class_add_list_and_duplicate_code(yard_store: Store) -> None:
    setup = open_show(yard_store, fee_cents=2500, max_entries=2)
    klass = competition.get_class(yard_store, competition_ref=setup["competition"], code="dressage")
    assert klass["entry_fee_cents"] == 2500
    assert (klass["entries_live"], klass["places_left"]) == (0, 2)
    with pytest.raises(ConflictError, match="already exists"):
        competition.add_class(
            yard_store,
            actor="jo",
            competition_ref=setup["competition"],
            code="DRESSAGE",
            name="Again",
            entry_fee_cents=100,
            max_entries=1,
        )
    page = competition.list_classes(yard_store, competition_ref=setup["competition"], page=Page())
    assert page["total"] == 1


def test_class_fee_and_capacity_edits(yard_store: Store) -> None:
    setup = open_show(yard_store)
    ref = setup["competition"]
    repriced = competition.set_class_fee(
        yard_store, actor="jo", competition_ref=ref, code="DRESSAGE", entry_fee_cents=3000
    )
    assert repriced["entry_fee_cents"] == 3000
    resized = competition.set_class_capacity(
        yard_store, actor="jo", competition_ref=ref, code="DRESSAGE", max_entries=5
    )
    assert resized["max_entries"] == 5
    with pytest.raises(ValidationError):
        competition.set_class_fee(
            yard_store, actor="jo", competition_ref=ref, code="DRESSAGE", entry_fee_cents=-1
        )
    move(yard_store, ref, "closed")
    with pytest.raises(ConflictError, match="frozen"):
        competition.set_class_fee(
            yard_store, actor="jo", competition_ref=ref, code="DRESSAGE", entry_fee_cents=1
        )
