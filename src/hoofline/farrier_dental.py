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


def add_chart(store: Store, *, actor: str, horse_ref: str, professional_ref: str,
              charted_on: str, interval_days: int = 365, sedation: bool = False,
              summary: str | None = None) -> dict[str, object]:
    """Open a draft dental chart with an active dentist.

    One draft per horse; findings attach while draft, finalizing
    stamps the next due date from the interval.
    """
    who = require_actor(actor)
    day = parse_iso_date(charted_on, "charted_on")
    days = fr.interval(interval_days, "interval_days", 90, 730)
    sedated = require_bool(sedation, "sedation")
    clean = optional_text(summary, "summary", max_length=1000)
    stamp, ref = fc.utc_now_iso(), fc.new_reference("DEN")
    with store.transaction() as conn:
        horse = fr.check_horse(conn, horse_ref)
        pro = fr.check_pro(conn, professional_ref, "dentist")
        if fr.exists(conn, "SELECT COUNT(*) FROM dental_charts WHERE horse_id = ?"
                            " AND status = 'draft'", (horse["id"],)):
            raise ConflictError("horse already has a draft dental chart",
                                detail=horse_ref)
        fr.insert(conn, "dental_charts",
                  {"ref": ref, "horse_id": horse["id"], "professional_id": pro["id"],
                   "status": "draft", "charted_on": day, "interval_days": days,
                   "sedation": int(sedated), "summary": clean}, who, stamp)
        fr.audit(conn, who, "farrier.dental.add", ref,
                 {"horse_ref": horse_ref, "professional_ref": professional_ref,
                  "charted_on": day, "interval_days": days,
                  "sedation": sedated}, stamp)
        return chart_view(fetch_chart(conn, ref))
