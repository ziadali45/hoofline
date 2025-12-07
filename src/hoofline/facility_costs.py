"""Facility costs: record, void, list, and spend inputs.

A cost is a positive USD-cent line pinned to one asset and
optionally to the work order and contractor that caused it; the
three must agree with each other. Voiding keeps the row with a
reason and excludes it from every total. See docs/facilities.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.facility_common import fetch_joined, meta

_SELECT = (
    "SELECT f.*, a.ref AS asset_ref, a.name AS asset_name,"
    " w.ref AS work_order_ref, c.ref AS contractor_ref,"
    " c.name AS contractor_name FROM facility_costs f"
    " JOIN facility_assets a ON a.id = f.asset_id"
    " LEFT JOIN facility_work_orders w ON w.id = f.work_order_id"
    " LEFT JOIN facility_contractors c ON c.id = f.contractor_id"
)


def cost_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "asset_ref": row.get("asset_ref"), "asset_name": row.get("asset_name"),
        "work_order_ref": row.get("work_order_ref"),
        "contractor_ref": row.get("contractor_ref"),
        "contractor_name": row.get("contractor_name"),
        "kind": str(row["kind"]), "status": str(row["status"]),
        "amount_cents": int(str(row["amount_cents"])),
        "incurred_on": str(row["incurred_on"]),
        "description": str(row["description"]), "invoice_ref": row["invoice_ref"],
        "void_reason": row["void_reason"], **meta(row),
    }


def fetch_cost(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined cost row by ref; NotFoundError when absent."""
    return fetch_joined(conn, "facility cost", ref, _SELECT, "f")
