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


def test_due_arithmetic_leap_and_month_boundaries(yard_store: Store) -> None:
    # 2024 is a leap year: 2024-02-28 + 2 days = 2024-03-01.
    leap = set_vacc(yard_store, interval_days=2, last_on="2024-02-28")
    assert leap["next_due_on"] == "2024-03-01"
    # Explicit next due without a last dose.
    worm = health.set_worm_programme(
        yard_store, actor="jo", horse_id=7, product="ivermectin",
        interval_days=84, next_due_on="2026-01-31",
    )
    assert worm["last_on"] is None and worm["next_due_on"] == "2026-01-31"
    with pytest.raises(ValidationError, match="disagrees"):
        set_vacc(yard_store, vaccine="tetanus", interval_days=365,
                 last_on="2025-03-01", next_due_on="2026-03-02")
    with pytest.raises(ValidationError, match="last_on or next_due_on"):
        set_vacc(yard_store, vaccine="tetanus", last_on=None)
    with pytest.raises(ValidationError, match="interval_days"):
        set_vacc(yard_store, vaccine="tetanus", interval_days=0)
