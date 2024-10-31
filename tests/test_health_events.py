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
        yard_store,
        kind="injury",
        detail="cut on fetlock",
        severity=4,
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
        yard_store,
        actor="jo",
        horse_id=7,
        professional_ref=str(pro["ref"]),
        scheduled_at="2026-03-01T09:00:00Z",
        duration_min=60,
        kind="emergency",
    )
    linked = add_event(yard_store, visit_ref=str(visit["ref"]))
    assert linked["visit_id"] == visit["id"]
    with pytest.raises(ValidationError, match="different horse"):
        add_event(yard_store, horse_id=8, visit_ref=str(visit["ref"]))


def seed_due(store: Store) -> None:
    health.set_vacc_programme(
        store,
        actor="jo",
        horse_id=7,
        vaccine="flu",
        interval_days=365,
        last_on="2025-03-05",
    )
    health.set_worm_programme(
        store,
        actor="jo",
        horse_id=7,
        product="ivermectin",
        interval_days=84,
        last_on="2025-12-10",
    )
    pro = health.add_professional(store, actor="jo", kind="farrier", name="Pat")
    visit = health.schedule_visit(
        store,
        actor="jo",
        horse_id=7,
        professional_ref=str(pro["ref"]),
        scheduled_at="2026-02-01T09:00:00Z",
        duration_min=60,
        kind="routine",
    )
    health.confirm_visit(store, actor="jo", ref=str(visit["ref"]))
    health.complete_visit(
        store,
        actor="jo",
        ref=str(visit["ref"]),
        findings="shod",
        cost_cents=9000,
        completed_at="2026-02-01T10:00:00Z",
        interval_days=42,
        bill=True,
        bill_owner_id=3,
    )


def test_combined_due_list_sorted(yard_store: Store) -> None:
    seed_due(yard_store)
    result = health.health_due(yard_store, today="2026-03-01", window_days=14)
    assert result["today"] == "2026-03-01" and result["window_days"] == 14
    items = result["items"]
    assert isinstance(items, list)
    kinds = [(item["programme_kind"], item["next_due_on"]) for item in items]
    assert kinds == [
        ("worming", "2026-03-04"),
        ("vaccination", "2026-03-05"),
        ("visit", "2026-03-15"),
    ]
    assert result["total"] == 3 and result["overdue"] == 0
    narrow = health.health_due(yard_store, today="2026-03-01", window_days=3)
    assert narrow["total"] == 1  # window reaches 2026-03-04 inclusive


def test_health_metrics_counts(yard_store: Store) -> None:
    seed_due(yard_store)
    add_event(yard_store)
    metrics = health.health_metrics(yard_store, today="2026-03-10")
    assert metrics["professionals_active"] == 1
    assert metrics["visits_total"] == 1
    assert metrics["visits_by_status"] == {"completed": 1}
    assert metrics["completed_cost_cents"] == 9000
    assert metrics["pending_invoice_cents"] == 9000
    assert metrics["health_events_total"] == 1
    assert metrics["vacc_programmes_active"] == 1
    assert metrics["worm_programmes_active"] == 1
    # Both programmes are past due by 2026-03-10.
    assert metrics["vacc_overdue"] == 1 and metrics["worm_overdue"] == 1
    with pytest.raises(ValidationError, match="today"):
        health.health_metrics(yard_store, today="10/03/2026")
