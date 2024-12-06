"""Visits: scheduling overlap, lifecycle, completion, billing."""

from __future__ import annotations

import pytest

from hoofline import health_records as health
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def make_pro(store: Store, name: str = "Pat", kind: str = "farrier") -> str:
    pro = health.add_professional(store, actor="jo", kind=kind, name=name)
    return str(pro["ref"])


def schedule(store: Store, pro: str, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "horse_id": 7,
        "professional_ref": pro,
        "scheduled_at": "2026-03-01T09:00:00Z",
        "duration_min": 60,
        "kind": "routine",
    }
    args.update(over)
    return health.schedule_visit(store, **args)  # type: ignore[arg-type]


def test_schedule_visit_computes_end(yard_store: Store) -> None:
    visit = schedule(yard_store, make_pro(yard_store))
    assert str(visit["ref"]).startswith("VIS-")
    assert visit["ends_at"] == "2026-03-01T10:00:00Z"
    assert visit["status"] == "scheduled"
    assert visit["billing_status"] == "not_billed"


def test_overlap_horse_and_professional_touching_ok(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    other = make_pro(yard_store, "Vera", "vet")
    schedule(yard_store, pro)
    # Same horse, different professional, overlapping: conflict.
    with pytest.raises(ConflictError, match="horse"):
        schedule(yard_store, other, scheduled_at="2026-03-01T09:30:00Z")
    # Same professional, different horse, overlapping: conflict.
    with pytest.raises(ConflictError, match="professional"):
        schedule(yard_store, pro, horse_id=8, scheduled_at="2026-03-01T09:59:00Z")
    # Touching endpoint [10:00, 11:00) does not conflict.
    touching = schedule(yard_store, pro, scheduled_at="2026-03-01T10:00:00Z")
    assert touching["scheduled_at"] == "2026-03-01T10:00:00Z"
    # Cancelled visits free the slot.
    health.cancel_visit(yard_store, actor="jo", ref=str(touching["ref"]), reason="off")
    again = schedule(yard_store, pro, scheduled_at="2026-03-01T10:00:00Z")
    assert again["status"] == "scheduled"


def test_schedule_validation(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    with pytest.raises(ValidationError, match="duration_min"):
        schedule(yard_store, pro, duration_min=0)
    with pytest.raises(ValidationError, match="duration_min"):
        schedule(yard_store, pro, duration_min=1441)
    with pytest.raises(ValidationError, match="horse_id"):
        schedule(yard_store, pro, horse_id=0)
    with pytest.raises(ValidationError, match="kind"):
        schedule(yard_store, pro, kind="checkup")
    with pytest.raises(ValidationError, match="timezone"):
        schedule(yard_store, pro, scheduled_at="2026-03-01T09:00:00")


def test_archived_professional_takes_no_visits(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    visit = schedule(yard_store, pro)
    with pytest.raises(ConflictError, match="open visits"):
        health.archive_professional(yard_store, actor="jo", ref=pro)
    health.cancel_visit(yard_store, actor="jo", ref=str(visit["ref"]), reason="off")
    health.archive_professional(yard_store, actor="jo", ref=pro)
    with pytest.raises(ConflictError, match="archived"):
        schedule(yard_store, pro, scheduled_at="2026-03-02T09:00:00Z")


def test_lifecycle_transitions_are_explicit(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    visit = schedule(yard_store, pro)
    ref = str(visit["ref"])
    # Completion requires confirmation first.
    with pytest.raises(ConflictError, match="scheduled to completed"):
        health.complete_visit(yard_store, actor="jo", ref=ref, findings="ok", cost_cents=100)
    confirmed = health.confirm_visit(yard_store, actor="jo", ref=ref)
    assert confirmed["status"] == "confirmed"
    with pytest.raises(ConflictError, match="confirmed to no_show"):
        health.no_show_visit(yard_store, actor="jo", ref=ref)
    cancelled = health.cancel_visit(yard_store, actor="jo", ref=ref, reason="rain")
    assert cancelled["cancellation_reason"] == "rain"
    with pytest.raises(ConflictError, match="cancelled to completed"):
        health.complete_visit(yard_store, actor="jo", ref=ref, findings="ok", cost_cents=100)
    with pytest.raises(ValidationError, match="reason"):
        health.cancel_visit(yard_store, actor="jo", ref=ref, reason=" ")


def confirmed_visit(store: Store, pro: str, **over: object) -> str:
    visit = schedule(store, pro, **over)
    health.confirm_visit(store, actor="jo", ref=str(visit["ref"]))
    return str(visit["ref"])


def test_complete_with_billing_and_next_due(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    ref = confirmed_visit(yard_store, pro)
    done = health.complete_visit(
        yard_store,
        actor="jo",
        ref=ref,
        findings="shod all round",
        cost_cents=12500,
        completed_at="2026-03-01T10:05:00Z",
        interval_days=42,
        bill=True,
        bill_owner_id=3,
    )
    assert done["status"] == "completed"
    assert done["cost_cents"] == 12500
    assert done["billed_cents"] == 12500
    assert done["billing_status"] == "pending_invoice"
    assert done["bill_owner_id"] == 3
    # 2026-03-01 + 42 days crosses the month boundary.
    assert done["next_due_on"] == "2026-04-12"
    with pytest.raises(ConflictError, match="completed to cancelled"):
        health.cancel_visit(yard_store, actor="jo", ref=ref, reason="late")


def test_complete_validation_paths(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    ref = confirmed_visit(yard_store, pro)
    base: dict[str, object] = {"actor": "jo", "ref": ref, "findings": "ok"}
    with pytest.raises(ValidationError, match="cost_cents"):
        health.complete_visit(yard_store, cost_cents=-1, **base)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="bill-owner-id"):
        health.complete_visit(yard_store, cost_cents=100, bill=True, **base)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="needs --bill"):
        health.complete_visit(yard_store, cost_cents=100, bill_owner_id=3, **base)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="disagrees"):
        health.complete_visit(
            yard_store,
            cost_cents=100,
            completed_at="2026-03-01T10:00:00Z",
            interval_days=42,
            next_due_on="2026-04-13",
            **base,  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError, match="before scheduled_at"):
        health.complete_visit(
            yard_store,
            cost_cents=100,
            completed_at="2026-03-01T08:00:00Z",
            **base,  # type: ignore[arg-type]
        )
    # Zero cost is explicit and valid; no bill means not_billed.
    done = health.complete_visit(
        yard_store,
        cost_cents=0,
        completed_at="2026-03-01T10:00:00Z",
        next_due_on="2026-04-12",
        **base,  # type: ignore[arg-type]
    )
    assert done["cost_cents"] == 0 and done["billed_cents"] is None
    assert done["next_due_on"] == "2026-04-12"


def test_reschedule_links_replacement(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    visit = schedule(yard_store, pro)
    moved = health.reschedule_visit(
        yard_store,
        actor="jo",
        ref=str(visit["ref"]),
        scheduled_at="2026-03-03T09:00:00Z",
        duration_min=45,
        reason="horse lame",
    )
    assert moved["status"] == "scheduled"
    assert moved["rescheduled_from_id"] == visit["id"]
    assert moved["rescheduled_from_ref"] == visit["ref"]
    assert moved["ends_at"] == "2026-03-03T09:45:00Z"
    old = health.get_visit(yard_store, str(visit["ref"]))
    assert old["status"] == "cancelled"
    # Rescheduling onto a busy slot rolls the whole move back.
    schedule(yard_store, pro, horse_id=9, scheduled_at="2026-03-04T09:00:00Z")
    with pytest.raises(ConflictError, match="professional"):
        health.reschedule_visit(
            yard_store,
            actor="jo",
            ref=str(moved["ref"]),
            scheduled_at="2026-03-04T09:30:00Z",
            duration_min=60,
            reason="x",
        )
    assert health.get_visit(yard_store, str(moved["ref"]))["status"] == "scheduled"


def test_list_visits_filters(yard_store: Store) -> None:
    pro = make_pro(yard_store)
    schedule(yard_store, pro)
    schedule(yard_store, pro, horse_id=8, scheduled_at="2026-03-01T11:00:00Z", kind="emergency")
    assert health.list_visits(yard_store, page=Page())["total"] == 2
    assert health.list_visits(yard_store, page=Page(), horse_id=8)["total"] == 1
    assert (
        health.list_visits(yard_store, page=Page(), professional_ref=pro, kind="emergency")["total"]
        == 1
    )
    with pytest.raises(ValidationError, match="sort"):
        health.list_visits(yard_store, page=Page(), sort="findings")
