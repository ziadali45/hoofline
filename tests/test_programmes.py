"""Vaccination/worming programmes: due arithmetic and dose records."""

from __future__ import annotations

import pytest

from hoofline import health_records as health
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def set_vacc(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "horse_id": 7,
        "vaccine": "flu",
        "interval_days": 365,
        "last_on": "2025-03-01",
    }
    args.update(over)
    return health.set_vacc_programme(store, **args)  # type: ignore[arg-type]


def test_set_programme_computes_next_due(yard_store: Store) -> None:
    programme = set_vacc(yard_store)
    assert programme["created"] is True
    assert programme["next_due_on"] == "2026-03-01"
    updated = set_vacc(yard_store, interval_days=180, last_on="2026-03-01")
    assert updated["created"] is False
    assert updated["next_due_on"] == "2026-08-28"
    assert health.list_vacc_programmes(yard_store, page=Page())["total"] == 1
