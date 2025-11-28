"""Report health invariants and metrics counters."""
from hoofline import report_definitions as definitions
from hoofline.observability import health_report, metric_counters
from hoofline.report_execute import run_definition
from hoofline.report_metrics import report_health, report_metrics
from hoofline.store import Store
from report_fixtures import JAN, seed_boxes


def _run_occupancy(store: Store) -> dict[str, object]:
    seed_boxes(store)
    definitions.set_definition(store, actor="jo", code="OCC", name="OCC",
                               kind="occupancy", params={"group_by": "barn"})
    return run_definition(store, actor="jo", code="OCC", **JAN, as_of="2027-01-31")


def test_health_ok_and_metrics_counters(yard_store: Store) -> None:
    _run_occupancy(yard_store)
    health = report_health(yard_store)
    assert health["status"] == "ok" and "1 definitions" in str(health["detail"])
    metrics = report_metrics(yard_store)
    assert metrics["runs_total"] == 1 and metrics["run_rows_total"] == 2
    assert metrics["broken_invariants"] == 0
    counters = metric_counters(yard_store)
    assert counters["reports_runs_total"] == 1
    report = health_report(yard_store)
    checks = report["checks"]
    assert isinstance(checks, list)
    assert {c["name"]: c["status"] for c in checks}["reports"] == "ok"


def test_tampered_snapshot_is_a_health_error(yard_store: Store) -> None:
    run = _run_occupancy(yard_store)
    with yard_store.transaction() as conn:
        conn.execute("DELETE FROM report_run_rows WHERE run_id = ?", (run["id"],))
    health = report_health(yard_store)
    assert health["status"] == "error"
    assert "invariant violations" in str(health["detail"])
