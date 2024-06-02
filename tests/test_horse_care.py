"""Measurements, flags, and notes for horses."""

import pytest
from test_horses import TODAY, make

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horse_care import (
    add_flag,
    add_measurement,
    add_note,
    clear_flag,
    list_flags,
    list_measurements,
    list_notes,
)
from hoofline.horses import show_horse, transition_horse
from hoofline.records import Page
from hoofline.store import Store


def test_measurement_weight_x10_round_trip(yard_store: Store) -> None:
    horse = make(yard_store)
    ref = str(horse["ref"])
    saved = add_measurement(yard_store, ref, actor="groom",
                            measured_on="2026-12-20", weight_kg_x10=5125,
                            condition_score=6, today=TODAY)
    assert saved["weight_kg_x10"] == 5125
    assert saved["weight_kg"] == "512.5"
    add_measurement(yard_store, ref, actor="groom", measured_on="2026-11-20",
                    weight_kg_x10=5050, condition_score=5, today=TODAY)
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
    args = {"actor": "groom", "measured_on": "2026-12-20",
            "weight_kg_x10": 5125, "condition_score": 6, "today": TODAY}
    with pytest.raises(ValidationError, match=match):
        add_measurement(yard_store, str(horse["ref"]), **{**args, **overrides})  # type: ignore[arg-type]
