"""Report runs: persistence, failed runs, KPI snapshots, immutability."""
import pytest

from hoofline import report_definitions as definitions
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page
from hoofline.report_execute import run_definition
from hoofline.report_runs import get_kpi, get_run, list_kpis, list_runs, snapshot_kpis
from hoofline.store import Store
from report_fixtures import JAN, seed_boxes, seed_invoice, seed_owner_horse


def _definition(store: Store, code: str = "OCC", kind: str = "occupancy",
                params: dict[str, object] | None = None) -> None:
    definitions.set_definition(store, actor="jo", code=code, name=code, kind=kind,
                               params=params)


def test_run_persists_rows_kpis_and_snapshot_is_immutable(yard_store: Store) -> None:
    seed_boxes(yard_store)
    _definition(yard_store, params={"group_by": "barn"})
    run = run_definition(yard_store, actor="jo", code="OCC", **JAN, as_of="2027-01-31")
    assert str(run["ref"]).startswith("RUN-") and run["status"] == "completed"
    assert run["row_count"] == 2 and run["definition_code"] == "OCC"
    rows = yard_store.query("SELECT group_key, numerator, denominator FROM report_run_rows"
                            " ORDER BY seq")
    assert rows == [{"group_key": "North", "numerator": 10, "denominator": 62},
                    {"group_key": "South", "numerator": 31, "denominator": 31}]
    kpis = list_kpis(yard_store, page=Page(), run_ref=str(run["ref"]))
    assert kpis["total"] == 1
    # Later data changes never rewrite the stored run.
    with yard_store.transaction() as conn:
        conn.execute("DELETE FROM box_assignments")
    again = get_run(yard_store, str(run["ref"]))
    result = again["result"]
    assert isinstance(result, dict)
    stored_kpis = result["kpis"]
    assert isinstance(stored_kpis, list) and stored_kpis[0]["value_bp"] == 4409


def test_ageing_run_persists_entries(yard_store: Store) -> None:
    owner_id, _ = seed_owner_horse(yard_store)
    seed_invoice(yard_store, owner_id, "INV-A", issued="2027-01-01", due="2027-01-15",
                 total=12345)
    _definition(yard_store, code="ARR", kind="ageing")
    run = run_definition(yard_store, actor="jo", code="ARR", **JAN, as_of="2027-03-01")
    entries = yard_store.query("SELECT bucket, balance_cents, days_overdue"
                               " FROM report_ageing_entries")
    assert entries == [{"bucket": "days_31_60", "balance_cents": 12345, "days_overdue": 45}]
    assert run["total_cents"] == 12345


def test_failed_run_is_recorded_and_archived_cannot_run(yard_store: Store) -> None:
    _definition(yard_store, code="BAD", kind="occupancy", params={"group_by": "owner"})
    with pytest.raises(ValidationError, match="group_by not supported"):
        run_definition(yard_store, actor="jo", code="BAD", **JAN, as_of="2027-01-31")
    failed = list_runs(yard_store, page=Page(), status="failed")
    assert failed["total"] == 1
    items = failed["items"]
    assert isinstance(items, list) and "group_by" in str(items[0]["error_detail"])
    definitions.set_definition_status(yard_store, actor="jo", code="BAD", status="archived")
    with pytest.raises(ConflictError, match="archived"):
        run_definition(yard_store, actor="jo", code="BAD", **JAN, as_of="2027-01-31")
    assert list_runs(yard_store, page=Page())["total"] == 1


def test_snapshot_kpis_outside_a_run(yard_store: Store) -> None:
    seed_boxes(yard_store)
    result = snapshot_kpis(yard_store, actor="jo", **JAN, as_of="2027-01-31")
    refs = result["kpi_refs"]
    assert isinstance(refs, list) and len(refs) >= 7
    occupancy_kpi = list_kpis(yard_store, page=Page(), metric="occupancy_bp")
    assert occupancy_kpi["total"] == 1
    items = occupancy_kpi["items"]
    assert isinstance(items, list)
    assert items[0]["value_bp"] == 4409 and items[0]["run_ref"] is None
    assert get_kpi(yard_store, str(items[0]["ref"]))["metric"] == "occupancy_bp"
