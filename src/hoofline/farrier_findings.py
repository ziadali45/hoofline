"""Dental findings per tooth on a draft chart; resolve when treated."""

from __future__ import annotations

import re
import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.farrier_migrations import (
    FINDING_ACTIONS,
    FINDING_KINDS,
    FINDING_STATUSES,
    SEVERITIES,
)
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_choice

_FROM = ("dental_findings f JOIN dental_charts d ON d.id = f.chart_id"
         " JOIN horses h ON h.id = d.horse_id")
_SELECT = ("SELECT f.*, d.ref AS chart_ref, h.ref AS horse_ref,"
           " h.name AS horse_name FROM " + _FROM)
_TOOTH = re.compile(r"^[1-8](0[1-9]|1[01])$")


def finding_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "chart_ref": row.get("chart_ref"),
        **fc.label_fields(row, "horse"),
        "tooth": str(row["tooth"]), "kind": str(row["kind"]),
        "severity": str(row["severity"]), "action": str(row["action"]),
        "status": str(row["status"]), "resolved_on": row["resolved_on"],
        "note": row["note"], **fc.meta(row),
    }


def fetch_finding(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined finding row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "dental finding", ref, _SELECT, "f")


def clean_tooth(value: str) -> str:
    """A Triadan tooth code: quadrant 1-8, tooth 01-11."""
    tooth = value.strip() if isinstance(value, str) else ""
    if not _TOOTH.match(tooth):
        raise ValidationError("tooth must be a Triadan code like 106", detail=tooth)
    return tooth
