"""Farrier visits: schedule, complete (advancing the cycle), cancel."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline.errors import ConflictError
from hoofline.schema.farrier_migrations import VISIT_STATUSES, WORK_KINDS
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
)

_FROM, _SELECT = fr.joined_select(
    "farrier_visits", "v",
    ", (SELECT ref FROM shoeing_cycles c WHERE c.id = v.cycle_id) AS cycle_ref,"
    " (SELECT COALESCE(SUM(amount_cents), 0) FROM care_costs k"
    " WHERE k.visit_id = v.id AND k.status = 'recorded') AS recorded_cost_cents")


def visit_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "cycle_ref": row.get("cycle_ref"),
        **fc.label_fields(row, "horse"), **fc.label_fields(row, "professional"),
        "work_kind": str(row["work_kind"]), "status": str(row["status"]),
        "scheduled_on": str(row["scheduled_on"]), "completed_on": row["completed_on"],
        "cost_cents": row["cost_cents"], "findings": row["findings"],
        "cancel_reason": row["cancel_reason"],
        "recorded_cost_cents": int(str(row.get("recorded_cost_cents") or 0)),
        **fc.meta(row),
    }


def fetch_visit(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined visit row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "farrier visit", ref, _SELECT, "v")
