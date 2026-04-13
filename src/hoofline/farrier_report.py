"""Farrier/dental reports: overdue sweep, spend, metrics, health."""

from __future__ import annotations

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline import farrier_cycles as cycles
from hoofline import farrier_dental as dental
from hoofline.records import Page
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_int


def overdue_sweep(store: Store, *, today: str,
                  grace_days: int = 0) -> dict[str, object]:
    """Past-due active cycles + latest finalized charts, after grace."""
    day = parse_iso_date(today, "today")
    grace = require_int(grace_days, "grace_days", minimum=0, maximum=90)
    cutoff = fc.add_days(day, -grace - 1)
    page = Page(limit=500)
    overdue_cycles = cycles.list_cycles(
        store, page=page, status="active", due_before=cutoff)["items"]
    assert isinstance(overdue_cycles, list)
    soon = cycles.list_cycles(
        store, page=page, status="active",
        due_before=fc.add_days(day, fr.DUE_WARN_DAYS))["items"]
    assert isinstance(soon, list)
    due_soon = [item for item in soon if isinstance(item, dict)
                and str(item["next_due_on"]) >= fc.add_days(day, -grace)]
    with store.transaction() as conn:
        dental_rows = conn.execute(
            dental._SELECT + " WHERE d.status = 'finalized' AND d.next_due_on <= ?"
            " AND NOT EXISTS (SELECT 1 FROM dental_charts n"
            " WHERE n.horse_id = d.horse_id AND n.status = 'finalized'"
            " AND (n.charted_on > d.charted_on"
            " OR (n.charted_on = d.charted_on AND n.id > d.id)))"
            " ORDER BY d.next_due_on, d.ref", (cutoff,)).fetchall()
        missed = fr.count(conn, "SELECT COUNT(*) FROM farrier_visits"
                                " WHERE status = 'scheduled' AND scheduled_on < ?",
                          (day,))
        severe = fr.count(conn, "SELECT COUNT(*) FROM dental_findings f"
                                " JOIN dental_charts d ON d.id = f.chart_id"
                                " WHERE f.status = 'open' AND f.severity = 'severe'"
                                " AND d.status != 'voided'", ())
    overdue_dental = [dental.chart_view(dict(row)) for row in dental_rows]
    return {"today": day, "grace_days": grace,
            "overdue_cycles": overdue_cycles,
            "overdue_cycle_count": len(overdue_cycles),
            "due_soon_cycles": due_soon, "due_soon_count": len(due_soon),
            "overdue_dental": overdue_dental,
            "overdue_dental_count": len(overdue_dental),
            "missed_visit_count": missed, "open_severe_finding_count": severe}
