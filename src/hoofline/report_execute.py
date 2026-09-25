"""Execute a saved definition and persist its snapshot atomically."""

from __future__ import annotations

import json
import sqlite3

from hoofline.errors import ConflictError, HooflineError
from hoofline.records import new_reference, stamp, utc_now_iso
from hoofline.report_common import as_of_date, audit, fetch_definition, period
from hoofline.report_compute import compute
from hoofline.report_runs import fetch_run, insert_kpi, run_view
from hoofline.store import Store
from hoofline.validation import require_actor


def _insert_run(
    conn: sqlite3.Connection,
    *,
    definition: dict[str, object],
    who: str,
    start: str,
    end: str,
    as_of: str,
    started: str,
    result: dict[str, object] | None,
    error: str | None,
) -> str:
    ref, finished = new_reference("RUN"), utc_now_iso()
    rows = result["rows"] if result else []
    if not isinstance(rows, list):
        raise TypeError("rows must be a list")
    conn.execute(
        "INSERT INTO report_runs (ref, definition_id, kind, period_start, period_end,"
        " as_of, status, started_at, finished_at, row_count, total_cents, result_json,"
        " error_detail, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ref,
            definition["id"],
            definition["kind"],
            start,
            end,
            as_of,
            "failed" if error else "completed",
            started,
            finished,
            len(rows),
            int(str(result["total_cents"])) if result else 0,
            json.dumps(result or {}, sort_keys=True),
            error,
            finished,
            who,
            finished,
            who,
        ),
    )
    return ref


def _persist(
    conn: sqlite3.Connection,
    run_id: int,
    who: str,
    moment: str,
    start: str,
    end: str,
    as_of: str,
    result: dict[str, object],
) -> None:
    rows, kpis = result["rows"], result["kpis"]
    if not isinstance(rows, list):
        raise TypeError("rows must be a list")
    conn.executemany(
        "INSERT INTO report_run_rows (run_id, seq, group_key, label, count_value,"
        " amount_cents, numerator, denominator, value_bp, detail_json, created_at,"
        " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                run_id,
                seq,
                i["group_key"],
                i["label"],
                i["count"],
                i["amount_cents"],
                i["numerator"],
                i["denominator"],
                i["value_bp"],
                json.dumps(i["detail"], sort_keys=True),
                moment,
                who,
                moment,
                who,
            )
            for seq, i in enumerate(rows, start=1)
        ],
    )
    if not isinstance(kpis, list):
        raise TypeError("kpis must be a list")
    for item in kpis:
        insert_kpi(conn, run_id, item, start, end, as_of, who, moment)
    entries = result.get("entries", [])
    if not isinstance(entries, list):
        raise TypeError("entries must be a list")
    conn.executemany(
        "INSERT INTO report_ageing_entries (run_id, invoice_id, owner_id, bucket, due_on,"
        " days_overdue, balance_cents, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                run_id,
                e["invoice_id"],
                e["owner_id"],
                e["bucket"],
                e["due_on"],
                e["days_overdue"],
                e["balance_cents"],
                moment,
                who,
                moment,
                who,
            )
            for e in entries
        ],
    )


def run_definition(
    store: Store,
    *,
    actor: str,
    code: str,
    period_start: str,
    period_end: str,
    as_of: str,
    at: str | None = None,
) -> dict[str, object]:
    """Execute one active definition; failures persist a failed run, then raise."""
    who, started = require_actor(actor), stamp(at)
    period(period_start, period_end)
    as_of_date(as_of)
    failure: HooflineError | None = None
    with store.transaction() as conn:
        definition = fetch_definition(conn, code)
        if definition["status"] == "archived":
            raise ConflictError("archived report definition cannot run", detail=code)
        params = json.loads(str(definition["params_json"]))

        def insert_run(result: dict[str, object] | None, error: str | None) -> str:
            return _insert_run(
                conn,
                definition=definition,
                who=who,
                start=period_start,
                end=period_end,
                as_of=as_of,
                started=started,
                result=result,
                error=error,
            )

        try:
            result = compute(
                store,
                kind=str(definition["kind"]),
                period_start=period_start,
                period_end=period_end,
                as_of=as_of,
                params=params,
            )
        except HooflineError as error:
            failure = error
            ref = insert_run(None, f"{error.code}: {error.message}")
            audit(
                conn,
                who,
                "report.run.failed",
                ref,
                {"definition": definition["code"], "error": error.code},
                utc_now_iso(),
            )
            result = {}
        if failure is not None:
            run = fetch_run(conn, ref)
        else:
            limit = params.get("limit_rows")
            if isinstance(limit, int):
                rows = result["rows"]
                if not isinstance(rows, list):
                    raise RuntimeError("expected rows to be a list")
                result = {**result, "rows": rows[:limit]}
            ref = insert_run(result, None)
            run = fetch_run(conn, ref)
            _persist(
                conn,
                int(str(run["id"])),
                who,
                utc_now_iso(),
                period_start,
                period_end,
                as_of,
                result,
            )
            audit(
                conn,
                who,
                "report.run.completed",
                ref,
                {
                    "definition": definition["code"],
                    "kind": definition["kind"],
                    "total_cents": result["total_cents"],
                },
                utc_now_iso(),
            )
    if failure is not None:
        raise failure
    return run_view(run)
