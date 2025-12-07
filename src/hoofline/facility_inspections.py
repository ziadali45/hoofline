"""Facility inspections: schedule, complete, cancel, due cycle.

At most one live (scheduled) inspection per asset and kind, held
by a partial unique index. Completing with ``pass``/``advisory``
schedules the next due date from the asset's interval; ``fail``
takes the asset out of service as unsafe and can raise urgent
follow-up work in the same transaction. See docs/facilities.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.facility_common import days_between, fetch_ref, meta

_SELECT = (
    "SELECT i.*, a.ref AS asset_ref, a.name AS asset_name,"
    " w.ref AS work_order_ref FROM facility_inspections i"
    " JOIN facility_assets a ON a.id = i.asset_id"
    " LEFT JOIN facility_work_orders w ON w.id = i.work_order_id"
)


def inspection_view(row: dict[str, object],
                    *, today: str | None = None) -> dict[str, object]:
    overdue = bool(today and row["status"] == "scheduled"
                   and str(row["scheduled_on"]) < today)
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "asset_ref": row.get("asset_ref"), "asset_name": row.get("asset_name"),
        "work_order_ref": row.get("work_order_ref"), "kind": str(row["kind"]),
        "status": str(row["status"]), "scheduled_on": str(row["scheduled_on"]),
        "inspector": str(row["inspector"]), "result": row["result"],
        "completed_on": row["completed_on"], "findings": row["findings"],
        "next_due_on": row["next_due_on"], "cancel_reason": row["cancel_reason"],
        "overdue": overdue,
        "days_overdue": days_between(str(row["scheduled_on"]), today) if overdue else 0,
        **meta(row),
    }


def fetch_inspection(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined inspection row by ref; NotFoundError when absent."""
    fetch_ref(conn, "inspection", ref)
    row = conn.execute(_SELECT + " WHERE i.ref = ?", (ref.strip(),)).fetchone()
    return dict(row)
