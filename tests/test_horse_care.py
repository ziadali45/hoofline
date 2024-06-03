"""Measurements, flags, and notes for horses."""

import pytest

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horse_care import (
    add_flag,
    add_measurement,
    clear_flag,
    list_flags,
    list_measurements,
    list_notes,
)
from hoofline.horse_care import add_note as append_note
from hoofline.horse_queries import show_horse
from hoofline.horses import transition_horse
from hoofline.records import Page
from hoofline.store import Store
from test_horses import TODAY, make


def test_measurement_weight_x10_round_trip(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    saved = add_measurement(
        yard_store,
        ref,
        actor="groom",
        measured_on="2026-12-20",
        weight_kg_x10=5125,
        condition_score=6,
        today=TODAY,
    )
    assert saved["weight_kg_x10"] == 5125
    assert saved["weight_kg"] == "512.5"
    add_measurement(
        yard_store,
        ref,
        actor="groom",
        measured_on="2026-11-20",
        weight_kg_x10=5050,
        condition_score=5,
        today=TODAY,
    )
    history = list_measurements(yard_store, ref, page=Page())
    items = history["items"]
    assert isinstance(items, list)
    assert [item["measured_on"] for item in items] == ["2026-12-20", "2026-11-20"]
    assert show_horse(yard_store, ref, today=TODAY)["latest_measurement"]["id"] == saved["id"]  # type: ignore[index]


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"weight_kg_x10": 499}, "weight"),
        ({"weight_kg_x10": 20001}, "weight"),
        ({"condition_score": 0}, "condition"),
        ({"condition_score": 10}, "condition"),
        ({"measured_on": "2027-01-01"}, "future"),
        ({"measured_on": "2019-01-01"}, "before birth"),
        ({"actor": ""}, "actor"),
    ],
)
def test_measurement_rejects(yard_store: Store, overrides: dict, match: str) -> None:  # type: ignore[type-arg]
    horse = make(yard_store)
    args = {
        "actor": "groom",
        "measured_on": "2026-12-20",
        "weight_kg_x10": 5125,
        "condition_score": 6,
        "today": TODAY,
    }
    with pytest.raises(ValidationError, match=match):
        add_measurement(yard_store, str(horse["ref"]), **{**args, **overrides})  # type: ignore[arg-type]


def test_flag_add_clear_history(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    flag = add_flag(yard_store, ref, actor="vet", kind="isolation", detail="new arrival, 14 days")
    assert flag["is_active"] == 1
    with pytest.raises(ConflictError, match="already exists"):
        add_flag(yard_store, ref, actor="vet", kind="isolation", detail="new arrival, 14 days")
    with pytest.raises(ValidationError, match="kind"):
        add_flag(yard_store, ref, actor="vet", kind="spicy", detail="x")
    assert list_flags(yard_store, ref, page=Page(), active_only=True)["total"] == 1
    cleared = clear_flag(yard_store, ref, actor="vet", flag_id=int(str(flag["id"])))
    assert cleared["is_active"] == 0
    assert cleared["cleared_by"] == "vet"
    assert list_flags(yard_store, ref, page=Page(), active_only=True)["total"] == 0
    assert list_flags(yard_store, ref, page=Page(), active_only=False)["total"] == 1
    with pytest.raises(ConflictError, match="already cleared"):
        clear_flag(yard_store, ref, actor="vet", flag_id=int(str(flag["id"])))
    with pytest.raises(NotFoundError):
        clear_flag(yard_store, ref, actor="vet", flag_id=9999)
    # Same flag can be raised again once the first is cleared.
    again = add_flag(yard_store, ref, actor="vet", kind="isolation", detail="new arrival, 14 days")
    assert again["id"] != flag["id"]


def test_notes_pinned_first_and_after_death(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    append_note(yard_store, ref, actor="mgr", body="loads well", pinned=False)
    append_note(yard_store, ref, actor="mgr", body="allergic to penicillin", pinned=True)
    notes = list_notes(yard_store, ref, page=Page())
    items = notes["items"]
    assert isinstance(items, list)
    assert items[0]["body"] == "allergic to penicillin"
    with pytest.raises(ValidationError, match="body"):
        append_note(yard_store, ref, actor="mgr", body=" ", pinned=False)
    transition_horse(
        yard_store,
        ref,
        actor="yard-manager",
        to_status="deceased",
        deceased_on="2026-12-02",
        deceased_note="colic, vet attended",
        today=TODAY,
    )
    memorial = append_note(yard_store, ref, actor="mgr", body="much loved", pinned=False)
    assert memorial["body"] == "much loved"
    with pytest.raises(ConflictError, match="deceased"):
        add_flag(yard_store, ref, actor="mgr", kind="medical", detail="late")
    with pytest.raises(ConflictError, match="deceased"):
        add_measurement(
            yard_store,
            ref,
            actor="mgr",
            measured_on="2026-12-20",
            weight_kg_x10=5000,
            condition_score=5,
            today=TODAY,
        )
