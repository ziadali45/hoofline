"""Report runs: persistence, failed runs, KPI snapshots, immutability."""
from hoofline import report_definitions as definitions
from hoofline.records import Page
from hoofline.report_execute import run_definition
from hoofline.report_runs import get_run, list_kpis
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
