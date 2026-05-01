"""Health report: ok when initialized, explicit errors before."""

from pathlib import Path

from conftest import make_owner
from hoofline.observability import check_owners, check_schema, health_report
from hoofline.store import Store


def test_health_ok_after_init(yard_store: Store) -> None:
    report = health_report(yard_store)
    assert report["ok"] is True
    assert report["version"] == "0.2.0"
    checks = report["checks"]
    assert isinstance(checks, list)
    assert {check["name"] for check in checks} == {
        "database",
        "schema",
        "owners",
        "horses",
        "disk",
        "yard",
        "stock",
        "livery",
        "billing",
        "health_records",
        "lessons",
        "arena",
        "rotas",
        "transport",
        "competitions",
        "notifications",
        "access",
        "reports",
        "portal",
        "portability",
        "facilities",
        "breeding",
        "insurance",
    }
    metrics = report["metrics"]
    assert isinstance(metrics, dict)
    assert metrics["stock"]["items_total"] == 0
    assert metrics["livery"]["contracts_total"] == 0
    assert metrics["billing"]["outstanding_cents"] == 0
    assert metrics["health_records"]["visits_total"] == 0
    assert metrics["health_records"]["vacc_overdue"] == 0
    assert metrics["lessons"]["lessons_total"] == 0
    assert metrics["arena"]["bookings_total"] == 0
    assert metrics["competitions"]["competitions_total"] == 0
    assert metrics["notifications"]["notifications_total"] == 0
    assert metrics["access"]["open_dq_issues"] == 0
    assert metrics["reports"]["definitions_total"] == 0
    assert metrics["portal"]["tokens_total"] == 0
    assert metrics["portability"]["bundles_total"] == 0
    assert metrics["insurance"]["policies_total"] == 0
    assert metrics["insurance"]["claims_open"] == 0
    assert all(check["status"] == "ok" for check in checks)
    yard = report["yard"]
    assert isinstance(yard, dict) and yard["status"] == "ok"
    metrics = report["metrics"]
    assert isinstance(metrics, dict) and "yard_boxes_total" in metrics["counters"]


def test_health_reports_uninitialized_schema(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        report = health_report(store)
        schema = check_schema(store)
    assert report["ok"] is False
    assert schema.status == "error"
    assert "not initialized" in schema.detail


def test_health_owners_counts_and_unmigrated(yard_store: Store, tmp_path: Path) -> None:
    assert check_owners(yard_store).detail == "0 owners"
    make_owner(yard_store)
    make_owner(yard_store, "Zoe", status="prospect")
    check = check_owners(yard_store)
    assert check.status == "ok" and check.detail == "2 owners (active=1, prospect=1)"
    with Store(tmp_path / "fresh.db") as store:
        assert check_owners(store).status == "error"
