"""Health events, combined due list, and aggregate metrics."""

from __future__ import annotations

import pytest

from hoofline import health_records as health
from hoofline.errors import ValidationError
from hoofline.records import Page
from hoofline.store import Store


def add_event(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "horse_id": 7,
        "kind": "observation",
        "detail": "bright and eating",
        "severity": 1,
        "at": "2026-03-01T08:00:00Z",
    }
    args.update(over)
    return health.add_event(store, **args)  # type: ignore[arg-type]


def test_add_and_list_events(yard_store: Store) -> None:
    add_event(yard_store)
    add_event(
        yard_store, kind="injury", detail="cut on fetlock", severity=4,
        at="2026-03-02T08:00:00Z",
    )
    add_event(yard_store, horse_id=8, kind="illness", detail="colic", severity=5)
    page = health.list_events(yard_store, page=Page(), horse_id=7)
    assert page["total"] == 2
    items = page["items"]
    assert isinstance(items, list)
    assert items[0]["kind"] == "injury"  # newest first by default sort
    severe = health.list_events(yard_store, page=Page(), min_severity=4)
    assert severe["total"] == 2


def test_event_validation_and_visit_link(yard_store: Store) -> None:
    with pytest.raises(ValidationError, match="severity"):
        add_event(yard_store, severity=0)
    with pytest.raises(ValidationError, match="severity"):
        add_event(yard_store, severity=6)
    with pytest.raises(ValidationError, match="kind"):
        add_event(yard_store, kind="note")
    pro = health.add_professional(yard_store, actor="jo", kind="vet", name="Vera")
    visit = health.schedule_visit(
        yard_store, actor="jo", horse_id=7, professional_ref=str(pro["ref"]),
        scheduled_at="2026-03-01T09:00:00Z", duration_min=60, kind="emergency",
    )
    linked = add_event(yard_store, visit_ref=str(visit["ref"]))
    assert linked["visit_id"] == visit["id"]
    with pytest.raises(ValidationError, match="different horse"):
        add_event(yard_store, horse_id=8, visit_ref=str(visit["ref"]))
