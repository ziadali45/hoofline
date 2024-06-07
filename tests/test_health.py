"""Health report: ok when initialized, explicit errors before."""

from pathlib import Path

from hoofline.observability import check_schema, health_report
from hoofline.store import Store


def test_health_ok_after_init(yard_store: Store) -> None:
    report = health_report(yard_store)
    assert report["ok"] is True
    assert report["version"] == "0.1.0"
    checks = report["checks"]
    assert isinstance(checks, list)
    assert {check["name"] for check in checks} == {
        "database", "schema", "disk", "stock"
    }
    metrics = report["metrics"]
    assert isinstance(metrics, dict)
    assert metrics["stock"]["items_total"] == 0
    assert all(check["status"] == "ok" for check in checks)


def test_health_reports_uninitialized_schema(tmp_path: Path) -> None:
    with Store(tmp_path / "yard.db") as store:
        report = health_report(store)
        schema = check_schema(store)
    assert report["ok"] is False
    assert schema.status == "error"
    assert "not initialized" in schema.detail
