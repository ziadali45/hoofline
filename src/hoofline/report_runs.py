"""Report runs (91), KPI snapshots (92), run rows (93), ageing entries (94)."""

from __future__ import annotations

import json
import sqlite3

from hoofline.errors import NotFoundError
from hoofline.records import Page, choice_filters, filtered_page, meta_view
from hoofline.report_common import KINDS, RUN_STATUSES
from hoofline.store import Store
from hoofline.validation import require_text


def run_view(row: dict[str, object]) -> dict[str, object]:
    return {"id": int(str(row["id"])), "ref": str(row["ref"]),
            "definition_id": int(str(row["definition_id"])),
            "definition_code": row.get("definition_code"), "kind": str(row["kind"]),
            "period_start": str(row["period_start"]), "period_end": str(row["period_end"]),
            "as_of": str(row["as_of"]), "status": str(row["status"]),
            "started_at": str(row["started_at"]), "finished_at": str(row["finished_at"]),
            "row_count": int(str(row["row_count"])),
            "total_cents": int(str(row["total_cents"])),
            "result": json.loads(str(row["result_json"])),
            "error_detail": row["error_detail"], **meta_view(row)}


def kpi_view(row: dict[str, object]) -> dict[str, object]:
    return {"id": int(str(row["id"])), "ref": str(row["ref"]),
            "run_id": row["run_id"], "run_ref": row.get("run_ref"),
            "metric": str(row["metric"]), "period_start": str(row["period_start"]),
            "period_end": str(row["period_end"]), "as_of": str(row["as_of"]),
            "numerator": int(str(row["numerator"])),
            "denominator": int(str(row["denominator"])), "value_bp": row["value_bp"],
            "value_cents": row["value_cents"], "unit": str(row["unit"]), **meta_view(row)}


def fetch_run(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "run ref", max_length=20)
    row = conn.execute(
        "SELECT r.*, d.code AS definition_code FROM report_runs r"
        " JOIN report_definitions d ON d.id = r.definition_id WHERE r.ref = ?",
        (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("report run not found", detail=cleaned)
    return dict(row)


def get_run(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return run_view(fetch_run(conn, ref))



_SORTS = {"started_at": "r.started_at", "kind": "r.kind", "as_of": "r.as_of",
          "total_cents": "r.total_cents"}
_KPI_SORTS = {"as_of": "k.as_of", "metric": "k.metric", "created_at": "k.created_at"}


def list_runs(store: Store, *, page: Page, sort: str = "-started_at",
              kind: str | None = None, status: str | None = None,
              definition: str | None = None) -> dict[str, object]:
    """Paged runs; exact kind/status/definition filters, allow-list sort."""
    clauses, params = choice_filters((("r.kind", kind, KINDS),
                                      ("r.status", status, RUN_STATUSES)))
    if definition is not None:
        clauses.append("d.code = ?")
        params.append(require_text(definition, "definition", max_length=41).upper())
    table = "report_runs r JOIN report_definitions d ON d.id = r.definition_id"
    return filtered_page(store, table=table, clauses=clauses, params=params, page=page,
                         sort=sort, sorts=_SORTS, view=run_view,
                         select="SELECT r.*, d.code AS definition_code", order="r.id")


def list_kpis(store: Store, *, page: Page, sort: str = "-as_of",
              metric: str | None = None, run_ref: str | None = None) -> dict[str, object]:
    """Paged KPI snapshots; exact metric/run filters, allow-list sort."""
    clauses: list[str] = []
    params: list[object] = []
    if metric is not None:
        clauses.append("k.metric = ?")
        params.append(require_text(metric, "metric", max_length=80))
    if run_ref is not None:
        clauses.append("r.ref = ?")
        params.append(require_text(run_ref, "run ref", max_length=20))
    table = "kpi_snapshots k LEFT JOIN report_runs r ON r.id = k.run_id"
    return filtered_page(store, table=table, clauses=clauses, params=params, page=page,
                         sort=sort, sorts=_KPI_SORTS, view=kpi_view,
                         select="SELECT k.*, r.ref AS run_ref", order="k.id")
