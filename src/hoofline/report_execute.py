"""Execute a saved definition and persist its snapshot atomically."""
from __future__ import annotations

import json
import sqlite3

from hoofline.records import new_reference, utc_now_iso


def _insert_run(conn: sqlite3.Connection, *, definition: dict[str, object], who: str,
                start: str, end: str, as_of: str, started: str,
                result: dict[str, object] | None, error: str | None) -> str:
    ref, finished = new_reference("RUN"), utc_now_iso()
    rows = result["rows"] if result else []
    assert isinstance(rows, list)  # grouped breakdown rows
    conn.execute(
        "INSERT INTO report_runs (ref, definition_id, kind, period_start, period_end,"
        " as_of, status, started_at, finished_at, row_count, total_cents, result_json,"
        " error_detail, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (ref, definition["id"], definition["kind"], start, end, as_of,
         "failed" if error else "completed", started, finished, len(rows),
         int(str(result["total_cents"])) if result else 0,
         json.dumps(result or {}, sort_keys=True), error, finished, who, finished, who))
    return ref


def _persist(conn: sqlite3.Connection, run_id: int, who: str, moment: str,
             start: str, end: str, as_of: str, result: dict[str, object]) -> None:
    rows, kpis = result["rows"], result["kpis"]
    assert isinstance(rows, list) and isinstance(kpis, list)
    conn.executemany(
        "INSERT INTO report_run_rows (run_id, seq, group_key, label, count_value,"
        " amount_cents, numerator, denominator, value_bp, detail_json, created_at,"
        " created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(run_id, seq, i["group_key"], i["label"], i["count"], i["amount_cents"],
          i["numerator"], i["denominator"], i["value_bp"],
          json.dumps(i["detail"], sort_keys=True), moment, who, moment, who)
         for seq, i in enumerate(rows, start=1)])
    conn.executemany(
        "INSERT INTO kpi_snapshots (ref, run_id, metric, period_start, period_end, as_of,"
        " numerator, denominator, value_bp, value_cents, unit, created_at, created_by,"
        " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(new_reference("KPI"), run_id, i["metric"], start, end, as_of, i["numerator"],
          i["denominator"], i["value_bp"], i["value_cents"], i["unit"], moment, who,
          moment, who) for i in kpis])
    entries = result.get("entries", [])
    assert isinstance(entries, list)
    conn.executemany(
        "INSERT INTO report_ageing_entries (run_id, invoice_id, owner_id, bucket, due_on,"
        " days_overdue, balance_cents, created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(run_id, e["invoice_id"], e["owner_id"], e["bucket"], e["due_on"],
          e["days_overdue"], e["balance_cents"], moment, who, moment, who) for e in entries])
