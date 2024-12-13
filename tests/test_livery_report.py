"""Livery metrics, health invariants, observability wiring."""

from datetime import date

from tests.livery_fixtures import draft, seed

from hoofline import livery
from hoofline.observability import health_report
from hoofline.store import Store


def test_metrics_and_health(yard_store: Store) -> None:
    horse_ref, owner_ref, _ = seed(yard_store)
    contract = draft(yard_store, horse_ref, owner_ref)
    ref = str(contract["ref"])
    livery.activate_contract(yard_store, actor="jo", ref=ref)
    livery.add_service(
        yard_store,
        actor="jo",
        ref=ref,
        code="CLIP",
        description="Clipping",
        qty=1,
        unit_cents=2500,
        effective_from="2026-01-01",
    )
    livery.hold_deposit(yard_store, actor="jo", ref=ref, amount_cents=100000, held_on="2026-01-01")
    metrics = livery.livery_metrics(yard_store, today=date(2026, 1, 10))
    assert metrics["contracts_total"] == 1
    assert metrics["by_status"] == {"active": 1}
    assert metrics["monthly_base_cents"] == 65000
    assert metrics["monthly_total_cents"] == 67500
    assert metrics["deposits_returnable_cents"] == 100000
    health = livery.livery_health(yard_store)
    assert health["status"] == "ok" and health["violations"] == []
    report = health_report(yard_store)
    names = [check["name"] for check in report["checks"]]
    assert "livery" in names
    assert report["metrics"]["livery"]["monthly_total_cents"] == 67500


def test_health_detects_orphan_owner(yard_store: Store) -> None:
    horse_ref, owner_ref, _ = seed(yard_store)
    contract = draft(yard_store, horse_ref, owner_ref)
    with yard_store.transaction() as conn:
        conn.execute("DELETE FROM horse_owners")
    health = livery.livery_health(yard_store)
    assert health["status"] == "error"
    assert any("co-owner" in item for item in health["violations"])
    assert contract["ref"]
