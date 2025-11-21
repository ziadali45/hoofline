"""Report runs (91), KPI snapshots (92), run rows (93), ageing entries (94)."""

from __future__ import annotations

import json
import sqlite3

from hoofline.errors import NotFoundError
from hoofline.records import meta_view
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

