"""Facility inspections: schedule, complete, cancel, due cycle.

At most one live (scheduled) inspection per asset and kind, held
by a partial unique index. Completing with ``pass``/``advisory``
schedules the next due date from the asset's interval; ``fail``
takes the asset out of service as unsafe and can raise urgent
follow-up work in the same transaction. See docs/facilities.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.facility_common import (
    audit,
    days_between,
    fetch_joined,
    fetch_ref,
    meta,
    update_row,
)
from hoofline.records import new_reference, utc_now_iso
from hoofline.schema.facility_migrations import INSPECTION_KINDS
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_choice, require_text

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
    return fetch_joined(conn, "inspection", ref, _SELECT, "i")


def schedule_inspection(store: Store, *, actor: str, asset_ref: str, kind: str,
                        scheduled_on: str, inspector: str) -> dict[str, object]:
    """Schedule one inspection; one live per asset and kind."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", INSPECTION_KINDS)
    scheduled = parse_iso_date(scheduled_on, "scheduled_on")
    clean_inspector = require_text(inspector, "inspector", max_length=120)
    stamp, ref = utc_now_iso(), new_reference("INSP")
    with store.transaction() as conn:
        asset = fetch_ref(conn, "facility asset", asset_ref)
        if asset["status"] == "retired":
            raise ConflictError("retired asset takes no inspections",
                                detail=str(asset["ref"]))
        live = conn.execute(
            "SELECT ref FROM facility_inspections WHERE asset_id = ? AND kind = ?"
            " AND status = 'scheduled'", (asset["id"], clean_kind)).fetchone()
        if live:
            raise ConflictError("a live inspection of this kind already exists",
                                detail=str(live[0]))
        conn.execute(
            "INSERT INTO facility_inspections (ref, asset_id, kind, status, scheduled_on,"
            " inspector, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 'scheduled', ?, ?, ?, ?, ?, ?)",
            (ref, asset["id"], clean_kind, scheduled, clean_inspector,
             stamp, who, stamp, who))
        audit(conn, who, "facility.inspection.schedule", ref,
              {"asset_ref": asset["ref"], "kind": clean_kind,
               "scheduled_on": scheduled, "inspector": clean_inspector}, stamp)
        return inspection_view(fetch_inspection(conn, ref))


def get_inspection(store: Store, ref: str,
                   *, today: str | None = None) -> dict[str, object]:
    day = parse_iso_date(today, "today") if today is not None else None
    with store.transaction() as conn:
        return inspection_view(fetch_inspection(conn, ref), today=day)


def _apply_result(conn: sqlite3.Connection, asset: dict[str, object], result: str,
                  findings: str | None, *, stamp: str, actor: str) -> None:
    """Move the asset to match an inspection result.

    ``fail`` parks it unsafe/out_of_service with the findings as
    the status note; ``advisory`` downgrades a good asset to fair;
    ``pass`` clears an unsafe asset back to fair/maintenance so a
    human still returns it to service explicitly.
    """
    if result == "fail":
        fields = {"condition": "unsafe", "status": "out_of_service",
                  "status_note": findings}
    elif result == "advisory" and asset["condition"] == "good":
        fields = {"condition": "fair"}
    elif result == "pass" and asset["condition"] == "unsafe":
        fields = {"condition": "fair", "status": "maintenance", "status_note": None}
    else:
        return
    if asset["status"] != "retired":
        update_row(conn, "facility_assets", asset["id"], fields, stamp=stamp, actor=actor)
