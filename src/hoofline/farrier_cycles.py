"""Shoeing cycles per horse: create, show, list, lifecycle."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.farrier_migrations import CYCLE_STATUSES, SHOE_KINDS
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
)

_FROM, _SELECT = fr.joined_select(
    "shoeing_cycles", "c",
    ", (SELECT COUNT(*) FROM farrier_visits v WHERE v.cycle_id = c.id"
    " AND v.status = 'scheduled') AS scheduled_visit_count,"
    " (SELECT COUNT(*) FROM farrier_visits v WHERE v.cycle_id = c.id"
    " AND v.status = 'completed') AS completed_visit_count")


def cycle_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        **fc.label_fields(row, "horse"), **fc.label_fields(row, "professional"),
        "shoe_kind": str(row["shoe_kind"]), "status": str(row["status"]),
        "interval_days": int(str(row["interval_days"])),
        "starts_on": str(row["starts_on"]), "last_shod_on": row["last_shod_on"],
        "next_due_on": str(row["next_due_on"]),
        "default_cost_cents": int(str(row["default_cost_cents"])),
        "note": row["note"], "end_reason": row["end_reason"],
        "scheduled_visit_count": int(str(row.get("scheduled_visit_count") or 0)),
        "completed_visit_count": int(str(row.get("completed_visit_count") or 0)),
        **fc.meta(row),
    }


def fetch_cycle(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined cycle row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "shoeing cycle", ref, _SELECT, "c")
