"""Report metrics and health invariants (migrations 90-94).

Invariants services enforce are re-counted here so direct database
edits surface as a health error: a completed run's ``row_count``
must match its stored rows, a KPI with zero denominator must not
carry a basis-point value, and ageing entries must sit in the
bucket their run's as-of date implies. Failed runs are a warning.
"""

from __future__ import annotations

from datetime import date

from hoofline.records import (
    counts_by_status,
    invariant_health,
    missing_health,
    scalar_int,
    table_present,
    total,
)
from hoofline.report_ageing import bucket_for
from hoofline.store import Store


def _bucket_mismatches(store: Store) -> int:
    rows = store.query(
        "SELECT e.bucket, e.due_on, r.as_of FROM report_ageing_entries e"
        " JOIN report_runs r ON r.id = e.run_id"
    )
    return sum(
        1
        for row in rows
        if bucket_for(
            (date.fromisoformat(str(row["as_of"])) - date.fromisoformat(str(row["due_on"]))).days
        )
        != row["bucket"]
    )


def report_metrics(store: Store) -> dict[str, object]:
    """Aggregate report counters for health/metrics reporting."""
    return {
        "definitions_total": total(store, "report_definitions"),
        "definitions_by_kind": counts_by_status(store, "report_definitions", "kind"),
        "definitions_by_status": counts_by_status(store, "report_definitions"),
        "runs_total": total(store, "report_runs"),
        "runs_by_status": counts_by_status(store, "report_runs"),
        "runs_by_kind": counts_by_status(store, "report_runs", "kind"),
        "runs_failed": total(store, "report_runs WHERE status = 'failed'"),
        "run_rows_total": total(store, "report_run_rows"),
        "kpi_snapshots_total": total(store, "kpi_snapshots"),
        "kpi_by_unit": counts_by_status(store, "kpi_snapshots", "unit"),
        "ageing_entries_total": total(store, "report_ageing_entries"),
        "ageing_balance_cents": scalar_int(
            store, "SELECT SUM(balance_cents) AS n FROM report_ageing_entries"
        ),
        "broken_invariants": scalar_int(
            store,
            "SELECT COUNT(*) AS n FROM report_runs r WHERE r.status = 'completed'"
            " AND r.row_count != (SELECT COUNT(*) FROM report_run_rows"
            "                     WHERE run_id = r.id)",
        )
        + scalar_int(
            store,
            "SELECT COUNT(*) AS n FROM kpi_snapshots"
            " WHERE denominator = 0 AND value_bp IS NOT NULL",
        )
        + _bucket_mismatches(store),
    }


def report_tables_present(store: Store) -> bool:
    return table_present(store, "report_definitions")


def report_health(store: Store) -> dict[str, object]:
    """Invariant status/detail for the top-level health report."""
    if not report_tables_present(store):
        return missing_health("report", status="error")
    metrics = report_metrics(store)
    broken = invariant_health("report", metrics, ("broken_invariants",))
    if broken is not None:
        return broken
    failed = int(str(metrics["runs_failed"]))
    detail = (
        f"{metrics['definitions_total']} definitions, {metrics['runs_total']} runs,"
        f" {metrics['kpi_snapshots_total']} KPI snapshots, {failed} failed"
    )
    return {"status": "warn" if failed else "ok", "detail": detail}
