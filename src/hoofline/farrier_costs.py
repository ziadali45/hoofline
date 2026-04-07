"""Care costs: USD-cent ledger lines against a visit or a chart."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.farrier_migrations import COST_KINDS, COST_METHODS, COST_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_text,
)

_FROM = ("care_costs k LEFT JOIN farrier_visits v ON v.id = k.visit_id"
         " LEFT JOIN dental_charts d ON d.id = k.chart_id"
         " LEFT JOIN horses h ON h.id = COALESCE(v.horse_id, d.horse_id)")
_SELECT = ("SELECT k.*, v.ref AS visit_ref, d.ref AS chart_ref,"
           " h.ref AS horse_ref, h.name AS horse_name FROM " + _FROM)


def cost_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "visit_ref": row.get("visit_ref"), "chart_ref": row.get("chart_ref"),
        **fc.label_fields(row, "horse"),
        "kind": str(row["kind"]), "amount_cents": int(str(row["amount_cents"])),
        "charged_on": str(row["charged_on"]), "method": str(row["method"]),
        "payee": str(row["payee"]), "external_ref": row["external_ref"],
        "status": str(row["status"]), "void_reason": row["void_reason"],
        **fc.meta(row),
    }


def fetch_cost(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined cost row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "care cost", ref, _SELECT, "k")
