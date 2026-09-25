"""Report runs (91), KPI snapshots (92), run rows (93), ageing entries (94)."""

from __future__ import annotations

import json
import sqlite3

from hoofline.errors import NotFoundError
from hoofline.records import Page, choice_filters, filtered_page, meta_view, new_reference, stamp
from hoofline.report_common import KINDS, RUN_STATUSES, as_of_date, audit, period
from hoofline.report_compute import compute
from hoofline.store import Store
from hoofline.validation import require_actor, require_text


def run_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "definition_id": int(str(row["definition_id"])),
        "definition_code": row.get("definition_code"),
        "kind": str(row["kind"]),
        "period_start": str(row["period_start"]),
        "period_end": str(row["period_end"]),
        "as_of": str(row["as_of"]),
        "status": str(row["status"]),
        "started_at": str(row["started_at"]),
        "finished_at": str(row["finished_at"]),
        "row_count": int(str(row["row_count"])),
        "total_cents": int(str(row["total_cents"])),
        "result": json.loads(str(row["result_json"])),
        "error_detail": row["error_detail"],
        **meta_view(row),
    }


def kpi_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "run_id": row["run_id"],
        "run_ref": row.get("run_ref"),
        "metric": str(row["metric"]),
        "period_start": str(row["period_start"]),
        "period_end": str(row["period_end"]),
        "as_of": str(row["as_of"]),
        "numerator": int(str(row["numerator"])),
        "denominator": int(str(row["denominator"])),
        "value_bp": row["value_bp"],
        "value_cents": row["value_cents"],
        "unit": str(row["unit"]),
        **meta_view(row),
    }


def fetch_run(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "run ref", max_length=20)
    row = conn.execute(
        "SELECT r.*, d.code AS definition_code FROM report_runs r"
        " JOIN report_definitions d ON d.id = r.definition_id WHERE r.ref = ?",
        (cleaned,),
    ).fetchone()
    if row is None:
        raise NotFoundError("report run not found", detail=cleaned)
    return dict(row)


def get_run(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return run_view(fetch_run(conn, ref))


_SORTS = {
    "started_at": "r.started_at",
    "kind": "r.kind",
    "as_of": "r.as_of",
    "total_cents": "r.total_cents",
}
_KPI_SORTS = {"as_of": "k.as_of", "metric": "k.metric", "created_at": "k.created_at"}


def list_runs(
    store: Store,
    *,
    page: Page,
    sort: str = "-started_at",
    kind: str | None = None,
    status: str | None = None,
    definition: str | None = None,
) -> dict[str, object]:
    """Paged runs; exact kind/status/definition filters, allow-list sort."""
    clauses, params = choice_filters((("r.kind", kind, KINDS), ("r.status", status, RUN_STATUSES)))
    if definition is not None:
        clauses.append("d.code = ?")
        params.append(require_text(definition, "definition", max_length=41).upper())
    runs_table = "report_runs r JOIN report_definitions d ON d.id = r.definition_id"
    return filtered_page(
        store,
        table=runs_table,
        clauses=clauses,
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        view=run_view,
        select="SELECT r.*, d.code AS definition_code",
        order="r.id",
    )


def list_kpis(
    store: Store,
    *,
    page: Page,
    sort: str = "-as_of",
    metric: str | None = None,
    run_ref: str | None = None,
) -> dict[str, object]:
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
    return filtered_page(
        store,
        table=table,
        clauses=clauses,
        params=params,
        page=page,
        sort=sort,
        sorts=_KPI_SORTS,
        view=kpi_view,
        select="SELECT k.*, r.ref AS run_ref",
        order="k.id",
    )


def insert_kpi(
    conn: sqlite3.Connection,
    run_id: int | None,
    item: dict[str, object],
    start: str,
    end: str,
    as_of: str,
    who: str,
    moment: str,
) -> str:
    """Persist one KPI snapshot row; returns its ``KPI-`` ref."""
    ref = new_reference("KPI")
    conn.execute(
        "INSERT INTO kpi_snapshots (ref, run_id, metric, period_start, period_end, as_of,"
        " numerator, denominator, value_bp, value_cents, unit, created_at, created_by,"
        " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ref,
            run_id,
            item["metric"],
            start,
            end,
            as_of,
            item["numerator"],
            item["denominator"],
            item["value_bp"],
            item["value_cents"],
            item["unit"],
            moment,
            who,
            moment,
            who,
        ),
    )
    return ref


def get_kpi(store: Store, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "kpi ref", max_length=20)
    row = store.query_one(
        "SELECT k.*, r.ref AS run_ref FROM kpi_snapshots k"
        " LEFT JOIN report_runs r ON r.id = k.run_id WHERE k.ref = ?",
        (cleaned,),
    )
    if row is None:
        raise NotFoundError("kpi snapshot not found", detail=cleaned)
    return kpi_view(row)


def snapshot_kpis(
    store: Store,
    *,
    actor: str,
    period_start: str,
    period_end: str,
    as_of: str,
    at: str | None = None,
) -> dict[str, object]:
    """Snapshot every headline KPI for a period, outside any definition run."""
    who, moment = require_actor(actor), stamp(at)
    period(period_start, period_end)
    as_of_date(as_of)
    with store.transaction() as conn:
        result = compute(
            store, kind="summary", period_start=period_start, period_end=period_end, as_of=as_of
        )
        kpis = result["kpis"]
        if not isinstance(kpis, list):
            raise TypeError("kpis must be a list")
        refs = [
            insert_kpi(conn, None, item, period_start, period_end, as_of, who, moment)
            for item in kpis
        ]
        audit(
            conn,
            who,
            "report.kpi.snapshot",
            as_of,
            {"period_start": period_start, "period_end": period_end, "kpis": len(refs)},
            moment,
        )
    return {
        "as_of": as_of,
        "period_start": period_start,
        "period_end": period_end,
        "kpi_refs": refs,
        "kpis": kpis,
    }
