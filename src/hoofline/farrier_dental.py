"""Dental charts: draft, findings, finalize (next due), void."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline.errors import ConflictError
from hoofline.schema.farrier_migrations import CHART_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_bool,
)

_FROM, _SELECT = fr.joined_select(
    "dental_charts", "d",
    ", (SELECT COUNT(*) FROM dental_findings f WHERE f.chart_id = d.id)"
    " AS finding_count,"
    " (SELECT COUNT(*) FROM dental_findings f WHERE f.chart_id = d.id"
    " AND f.status = 'open') AS open_finding_count,"
    " (SELECT COALESCE(SUM(amount_cents), 0) FROM care_costs k"
    " WHERE k.chart_id = d.id AND k.status = 'recorded') AS recorded_cost_cents")


def chart_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        **fc.label_fields(row, "horse"), **fc.label_fields(row, "professional"),
        "status": str(row["status"]), "charted_on": str(row["charted_on"]),
        "interval_days": int(str(row["interval_days"])),
        "next_due_on": row["next_due_on"],
        "sedation": bool(int(str(row["sedation"]))),
        "summary": row["summary"], "void_reason": row["void_reason"],
        "finding_count": int(str(row.get("finding_count") or 0)),
        "open_finding_count": int(str(row.get("open_finding_count") or 0)),
        "recorded_cost_cents": int(str(row.get("recorded_cost_cents") or 0)),
        **fc.meta(row),
    }


def fetch_chart(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined chart row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "dental chart", ref, _SELECT, "d")
