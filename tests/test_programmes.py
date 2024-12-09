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
        yard_store,
        actor="jo",
        horse_id=7,
        product="ivermectin",
        interval_days=84,
        next_due_on="2026-01-31",
    )
    assert worm["last_on"] is None and worm["next_due_on"] == "2026-01-31"
    with pytest.raises(ValidationError, match="disagrees"):
        set_vacc(
            yard_store,
            vaccine="tetanus",
            interval_days=365,
            last_on="2025-03-01",
            next_due_on="2026-03-02",
        )
    with pytest.raises(ValidationError, match="last_on or next_due_on"):
        set_vacc(yard_store, vaccine="tetanus", last_on=None)
    with pytest.raises(ValidationError, match="interval_days"):
        set_vacc(yard_store, vaccine="tetanus", interval_days=0)


def test_record_dose_advances_from_given_date(yard_store: Store) -> None:
    set_vacc(yard_store, interval_days=365, last_on="2025-03-01")
    # Given 10 days late: next due is given + interval, not old due + interval.
    result = health.record_vaccination(
        yard_store,
        actor="jo",
        horse_id=7,
        vaccine="flu",
        given_on="2026-03-11",
        batch="B-123",
        given_by="Dr Vera",
    )
    programme = result["programme"]
    assert isinstance(programme, dict)
    assert programme["last_on"] == "2026-03-11"
    assert programme["next_due_on"] == "2027-03-11"
    record = result["record"]
    assert isinstance(record, dict)
    assert record["batch"] == "B-123" and record["given_by"] == "Dr Vera"
    assert health.list_vacc_records(yard_store, page=Page())["total"] == 1
    with pytest.raises(ConflictError, match="before the last"):
        health.record_vaccination(
            yard_store,
            actor="jo",
            horse_id=7,
            vaccine="flu",
            given_on="2026-03-10",
            batch="B-124",
            given_by="Dr Vera",
        )
    with pytest.raises(NotFoundError, match="programme"):
        health.record_vaccination(
            yard_store,
            actor="jo",
            horse_id=7,
            vaccine="rabies",
            given_on="2026-03-11",
            batch="B-1",
            given_by="Dr Vera",
        )


def test_worming_dose_and_weight(yard_store: Store) -> None:
    health.set_worm_programme(
        yard_store,
        actor="jo",
        horse_id=7,
        product="ivermectin",
        interval_days=84,
        last_on="2026-01-01",
    )
    result = health.record_worming(
        yard_store,
        actor="jo",
        horse_id=7,
        product="ivermectin",
        given_on="2026-03-26",
        dose_mg=6000,
        weight_kg_x10=5000,
    )
    record = result["record"]
    assert isinstance(record, dict)
    # 6000 mg / 500.0 kg = 12.00 mg/kg -> x100 = 1200.
    assert record["dose_mg_per_kg_x100"] == 1200
    programme = result["programme"]
    assert isinstance(programme, dict)
    assert programme["next_due_on"] == "2026-06-18"
    with pytest.raises(ValidationError, match="dose_mg"):
        health.record_worming(
            yard_store,
            actor="jo",
            horse_id=7,
            product="ivermectin",
            given_on="2026-06-18",
            dose_mg=0,
            weight_kg_x10=5000,
        )
    with pytest.raises(ValidationError, match="weight_kg_x10"):
        health.record_worming(
            yard_store,
            actor="jo",
            horse_id=7,
            product="ivermectin",
            given_on="2026-06-18",
            dose_mg=6000,
            weight_kg_x10=100,
        )


def test_due_window_boundary_inclusive_and_overdue(yard_store: Store) -> None:
    set_vacc(yard_store, interval_days=30, last_on="2026-02-01")  # due 2026-03-03
    set_vacc(
        yard_store, vaccine="tetanus", interval_days=30, last_on="2026-02-02"
    )  # due 2026-03-04
    health.set_worm_programme(
        yard_store,
        actor="jo",
        horse_id=7,
        product="ivermectin",
        interval_days=84,
        last_on="2025-12-01",  # due 2026-02-23, overdue
    )
    # Window 14 from 2026-02-17 reaches 2026-03-03 inclusive, not 03-04.
    due = health.vacc_due(yard_store, today="2026-02-17", window_days=14)
    assert [item["vaccine"] for item in due] == ["flu"]
    assert due[0]["days_until_due"] == 14 and due[0]["overdue"] is False
    worm_due = health.worm_due(yard_store, today="2026-03-01", window_days=14)
    assert len(worm_due) == 1 and worm_due[0]["overdue"] is True
    assert worm_due[0]["days_until_due"] == -6
    with pytest.raises(ValidationError, match="window_days"):
        health.vacc_due(yard_store, today="2026-03-01", window_days=-1)


def test_archive_programme_blocks_record_and_reset(yard_store: Store) -> None:
    set_vacc(yard_store)
    archived = health.archive_vacc_programme(yard_store, actor="jo", horse_id=7, vaccine="flu")
    assert archived["status"] == "archived"
    assert health.vacc_due(yard_store, today="2026-03-01", window_days=365) == []
    with pytest.raises(ConflictError, match="archived"):
        health.record_vaccination(
            yard_store,
            actor="jo",
            horse_id=7,
            vaccine="flu",
            given_on="2026-03-01",
            batch="B-1",
            given_by="Dr Vera",
        )
    with pytest.raises(ConflictError, match="archived"):
        set_vacc(yard_store, last_on="2026-03-01")
