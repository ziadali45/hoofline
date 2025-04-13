"""Staff pay periods, rota metrics, and health invariants."""

from __future__ import annotations

import pytest

from conftest import rota_assign, rota_setup
from hoofline import rota
from hoofline.errors import ValidationError
from hoofline.observability import health_report, metric_counters
from hoofline.store import Store


def _worked(store: Store, refs: dict[str, str], date: str, approve: bool = True) -> str:
    ref = str(rota_assign(store, refs, date=date)["ref"])
    rota.clock_in(store, actor="jo", assignment_ref=ref, at=f"{date}T06:00:00Z")
    rota.clock_out(store, actor="jo", assignment_ref=ref, at=f"{date}T14:00:00Z")
    if approve:
        rota.approve_entry(store, actor="ana", assignment_ref=ref)
    return ref


def test_staff_pay_period_boundaries(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    _worked(yard_store, refs, "2026-01-05")
    _worked(yard_store, refs, "2026-01-07")
    _worked(yard_store, refs, "2026-01-12", approve=False)
    absent = rota_assign(yard_store, refs, date="2026-01-09")
    rota.mark_absent(yard_store, actor="mgr", ref=str(absent["ref"]), reason="sick")
    pay = rota.staff_pay(yard_store, staff_ref=refs["jo"],
                         from_date="2026-01-05", to_date="2026-01-11")
    assert pay["entries_approved"] == 2
    assert pay["approved_minutes"] == 900
    assert pay["pay_cents"] == 27000
    assert pay["absent_assignments"] == 1
    with pytest.raises(ValidationError):
        rota.staff_pay(yard_store, staff_ref=refs["jo"],
                       from_date="2026-01-11", to_date="2026-01-05")


def test_rota_metrics_and_health(yard_store: Store) -> None:
    refs = rota_setup(yard_store)
    _worked(yard_store, refs, "2026-01-05")
    metrics = rota.rota_metrics(yard_store)
    assert metrics["staff_active"] == 2
    assert metrics["assignments_total"] == 1
    assert metrics["approved_minutes"] == 450
    assert metrics["overlapping_live_assignments"] == 0
    assert rota.rota_health(yard_store)["status"] == "ok"
    report = health_report(yard_store)
    names = [check["name"] for check in report["checks"]]  # type: ignore[union-attr]
    assert "rotas" in names
    counters = metric_counters(yard_store)
    assert counters["rotas_staff_active"] == 2
    assert counters["rotas_approved_minutes"] == 450
