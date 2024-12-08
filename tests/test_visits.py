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
