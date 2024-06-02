"""Horses: creation, validation, listing, lifecycle, stats."""

from datetime import date

import pytest

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horse_queries import horse_stats, list_horses, passport_warning, show_horse
from hoofline.horses import (
    add_horse,
    ensure_bookable,
    get_horse,
    transition_horse,
    update_horse,
)
from hoofline.records import Page
from hoofline.store import Store

TODAY = date(2026, 12, 28)
BASE = {
    "actor": "yard-manager",
    "name": "Amber",
    "breed": "Arabian",
    "sex": "mare",
    "birth_date": "2020-05-01",
    "colour": "bay",
    "height_cm": 152,
    "status": "resident",
    "today": TODAY,
}


def make(store: Store, **overrides: object) -> dict[str, object]:
    return add_horse(store, **{**BASE, **overrides})  # type: ignore[arg-type]


def test_add_horse_is_audited(yard_store: Store) -> None:
    horse = make(yard_store)
    assert str(horse["ref"]).startswith("HRS-")
    assert horse["status"] == "resident"
    audit = yard_store.query("SELECT action, actor FROM audit_log")
    assert audit == [{"action": "horse.add", "actor": "yard-manager"}]
    shown = show_horse(yard_store, str(horse["ref"]), today=TODAY)
    assert shown["owners"] == []
    assert shown["passport"] is None
    assert shown["passport_warning"] == "missing"


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"actor": "  "}, "actor"),
        ({"name": ""}, "name"),
        ({"sex": "filly"}, "sex"),
        ({"status": "retired"}, "status"),
        ({"birth_date": "2027-01-01"}, "future"),
        ({"birth_date": "01/05/2020"}, "birth_date"),
        ({"height_cm": 79}, "height_cm"),
        ({"height_cm": 221}, "height_cm"),
        ({"height_cm": True}, "height_cm"),
    ],
)
def test_add_horse_rejects_bad_input(
    yard_store: Store, overrides: dict[str, object], match: str
) -> None:
    with pytest.raises(ValidationError, match=match):
        make(yard_store, **overrides)
    assert list_horses(yard_store, page=Page())["total"] == 0


def test_list_filter_search_sort_page(yard_store: Store) -> None:
    make(yard_store, name="Amber")
    make(yard_store, name="Basil", breed="Cob", sex="gelding", status="expected")
    make(yard_store, name="Clover", height_cm=160)
    page = list_horses(yard_store, page=Page(limit=2), sort="-height_cm")
    assert page["total"] == 3
    assert page["has_more"] is True
    items = page["items"]
    assert isinstance(items, list)
    assert [item["name"] for item in items] == ["Clover", "Amber"]
    residents = list_horses(yard_store, page=Page(), status="resident")
    assert residents["total"] == 2
    found = list_horses(yard_store, page=Page(), search="cob")
    assert found["total"] == 1
    with pytest.raises(ValidationError, match="sort"):
        list_horses(yard_store, page=Page(), sort="ref; DROP TABLE horses")
    with pytest.raises(ValidationError, match="status"):
        list_horses(yard_store, page=Page(), status="gone")


def test_update_and_not_found(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    updated = update_horse(
        yard_store, ref, actor="vet", colour="chestnut", height_cm=153, today=TODAY
    )
    assert updated["colour"] == "chestnut"
    assert updated["name"] == "Amber"
    assert updated["updated_by"] == "vet"
    with pytest.raises(ValidationError, match="at least one"):
        update_horse(yard_store, ref, actor="vet")
    with pytest.raises(ValidationError, match="height_cm"):
        update_horse(yard_store, ref, actor="vet", height_cm=300)
    with pytest.raises(NotFoundError):
        get_horse(yard_store, "HRS-XXXXXX")
    with pytest.raises(ValidationError, match="actor"):
        update_horse(yard_store, ref, actor=" ", name="New")


def test_lifecycle_round_trip_and_bookable(yard_store: Store) -> None:
    horse = make(yard_store, status="expected")
    ref = str(horse["ref"])
    with pytest.raises(ConflictError, match="not resident"):
        ensure_bookable(horse)
    resident = transition_horse(yard_store, ref, actor="mgr", to_status="resident")
    ensure_bookable(resident)
    away = transition_horse(yard_store, ref, actor="mgr", to_status="away")
    assert away["status"] == "away"
    with pytest.raises(ConflictError, match="away to away"):
        transition_horse(yard_store, ref, actor="mgr", to_status="away")
    back = transition_horse(yard_store, ref, actor="mgr", to_status="resident")
    retired = transition_horse(yard_store, ref, actor="mgr", to_status="retired")
    assert back["status"] == "resident"
    with pytest.raises(ConflictError, match="not resident"):
        ensure_bookable(retired)
    with pytest.raises(ConflictError, match="retired to resident"):
        transition_horse(yard_store, ref, actor="mgr", to_status="resident")


def test_deceased_requires_date_and_note(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    with pytest.raises(ValidationError, match="deceased_on"):
        transition_horse(yard_store, ref, actor="mgr", to_status="deceased")
    with pytest.raises(ValidationError, match="only apply"):
        transition_horse(yard_store, ref, actor="mgr", to_status="away", deceased_note="misplaced")
    with pytest.raises(ValidationError, match="before birth"):
        transition_horse(
            yard_store,
            ref,
            actor="mgr",
            to_status="deceased",
            deceased_on="2019-01-01",
            deceased_note="colic",
            today=TODAY,
        )
    dead = transition_horse(
        yard_store,
        ref,
        actor="mgr",
        to_status="deceased",
        deceased_on="2026-12-01",
        deceased_note="colic",
        today=TODAY,
    )
    assert dead["deceased_on"] == "2026-12-01"
    with pytest.raises(ConflictError, match="deceased to resident"):
        transition_horse(yard_store, ref, actor="mgr", to_status="resident")
    with pytest.raises(ConflictError, match="cannot be updated"):
        update_horse(yard_store, ref, actor="mgr", name="Ghost", today=TODAY)
    with pytest.raises(ConflictError, match="not resident"):
        ensure_bookable(dead)


def test_stats_counts_status_and_passport_risk(yard_store: Store) -> None:
    make(yard_store, name="Amber")
    make(yard_store, name="Basil", status="expected")
    old = make(yard_store, name="Clover")
    transition_horse(yard_store, str(old["ref"]), actor="mgr", to_status="retired")
    stats = horse_stats(yard_store, today=TODAY)
    assert stats["total"] == 3
    assert stats["by_status"] == {
        "expected": 1,
        "resident": 1,
        "away": 0,
        "retired": 1,
        "deceased": 0,
    }
    assert stats["passport_missing"] == 2  # retired horse is excluded
    assert stats["passport_expired"] == 0
    assert stats["active_flags"] == 0


def test_passport_warning_window() -> None:
    assert passport_warning(None, TODAY) == "missing"
    assert passport_warning({"expires_on": "2026-12-27"}, TODAY) == "expired"
    assert passport_warning({"expires_on": "2026-12-28"}, TODAY) == "expires_soon"
    assert passport_warning({"expires_on": "2027-01-27"}, TODAY) == "expires_soon"
    assert passport_warning({"expires_on": "2027-01-28"}, TODAY) is None
