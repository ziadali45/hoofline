"""Farrier/dental reports: overdue sweep, spend, metrics, health."""

from __future__ import annotations

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline import farrier_cycles as cycles
from hoofline import farrier_dental as dental
from hoofline.errors import ValidationError
from hoofline.records import (
    Page,
    counts_by_status,
    invariant_counts,
    table_present,
    total,
)
from hoofline.records import sum_sql as _sum
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_int


def overdue_sweep(store: Store, *, today: str, grace_days: int = 0) -> dict[str, object]:
    """Past-due active cycles + latest finalized charts, after grace."""
    day = parse_iso_date(today, "today")
    grace = require_int(grace_days, "grace_days", minimum=0, maximum=90)
    cutoff = fc.add_days(day, -grace - 1)
    page = Page(limit=500)
    overdue_cycles = cycles.list_cycles(store, page=page, status="active", due_before=cutoff)[
        "items"
    ]
    if not isinstance(overdue_cycles, list):
        raise TypeError("overdue_cycles must be a list")
    soon = cycles.list_cycles(
        store, page=page, status="active", due_before=fc.add_days(day, fr.DUE_WARN_DAYS)
    )["items"]
    if not isinstance(soon, list):
        raise TypeError("soon must be a list")
    due_soon = [
        item
        for item in soon
        if isinstance(item, dict) and str(item["next_due_on"]) >= fc.add_days(day, -grace)
    ]
    with store.transaction() as conn:
        dental_rows = conn.execute(
            dental._SELECT + " WHERE d.status = 'finalized' AND d.next_due_on <= ?"
            " AND NOT EXISTS (SELECT 1 FROM dental_charts n"
            " WHERE n.horse_id = d.horse_id AND n.status = 'finalized'"
            " AND (n.charted_on > d.charted_on"
            " OR (n.charted_on = d.charted_on AND n.id > d.id)))"
            " ORDER BY d.next_due_on, d.ref",
            (cutoff,),
        ).fetchall()
        missed = fr.count(
            conn,
            "SELECT COUNT(*) FROM farrier_visits WHERE status = 'scheduled' AND scheduled_on < ?",
            (day,),
        )
        severe = fr.count(
            conn,
            "SELECT COUNT(*) FROM dental_findings f"
            " JOIN dental_charts d ON d.id = f.chart_id"
            " WHERE f.status = 'open' AND f.severity = 'severe'"
            " AND d.status != 'voided'",
            (),
        )
    overdue_dental = [dental.chart_view(dict(row)) for row in dental_rows]
    return {
        "today": day,
        "grace_days": grace,
        "overdue_cycles": overdue_cycles,
        "overdue_cycle_count": len(overdue_cycles),
        "due_soon_cycles": due_soon,
        "due_soon_count": len(due_soon),
        "overdue_dental": overdue_dental,
        "overdue_dental_count": len(overdue_dental),
        "missed_visit_count": missed,
        "open_severe_finding_count": severe,
    }


def spend_report(store: Store, *, from_on: str, to_on: str) -> dict[str, object]:
    """Recorded care-cost spend in a charged-date window, USD cents."""
    start, end = parse_iso_date(from_on, "from_on"), parse_iso_date(to_on, "to_on")
    if end < start:
        raise ValidationError("to_on must not precede from_on", detail=end)
    where = "status = 'recorded' AND charged_on BETWEEN ? AND ?"
    with store.transaction() as conn:
        by_kind = {
            str(row["kind"]): int(str(row["cents"]))
            for row in conn.execute(
                f"SELECT kind, SUM(amount_cents) AS cents FROM care_costs WHERE {where}"
                " GROUP BY kind ORDER BY kind",
                (start, end),
            ).fetchall()
        }
        by_horse = [
            {"horse_ref": row["ref"], "horse_name": row["name"], "cents": int(str(row["cents"]))}
            for row in conn.execute(
                "SELECT h.ref, h.name, SUM(k.amount_cents) AS cents FROM care_costs k"
                " LEFT JOIN farrier_visits v ON v.id = k.visit_id"
                " LEFT JOIN dental_charts d ON d.id = k.chart_id"
                " JOIN horses h ON h.id = COALESCE(v.horse_id, d.horse_id)"
                f" WHERE k.{where} GROUP BY h.id ORDER BY cents DESC, h.ref",
                (start, end),
            ).fetchall()
        ]
        visit_cents = fr.sum_cents(
            conn,
            "SELECT COALESCE(SUM(cost_cents), 0) FROM farrier_visits"
            " WHERE status = 'completed' AND completed_on BETWEEN ? AND ?",
            (start, end),
        )
    return {
        "from_on": start,
        "to_on": end,
        "by_kind_cents": by_kind,
        "total_cents": sum(by_kind.values()),
        "by_horse": by_horse,
        "completed_visit_cost_cents": visit_cents,
    }


def farrier_tables_present(store: Store) -> bool:
    return table_present(store, "shoeing_cycles")


_COUNT = "SELECT COUNT(*) AS n FROM "
_INVARIANT_SQL = {
    "double_live_cycles": _COUNT + "(SELECT horse_id FROM shoeing_cycles"
    " WHERE status IN ('active', 'paused') GROUP BY horse_id HAVING COUNT(*) > 1)",
    "cycle_pro_not_farrier": _COUNT + "shoeing_cycles c"
    " JOIN professionals p ON p.id = c.professional_id WHERE p.kind != 'farrier'",
    "visit_cycle_mismatch": _COUNT + "farrier_visits v"
    " JOIN shoeing_cycles c ON c.id = v.cycle_id"
    " WHERE c.horse_id != v.horse_id OR c.professional_id != v.professional_id",
    "chart_pro_not_dentist": _COUNT + "dental_charts d"
    " JOIN professionals p ON p.id = d.professional_id WHERE p.kind != 'dentist'",
    "double_draft_charts": _COUNT + "(SELECT horse_id FROM dental_charts"
    " WHERE status = 'draft' GROUP BY horse_id HAVING COUNT(*) > 1)",
    "cost_parent_mismatch": _COUNT + "care_costs k"
    " LEFT JOIN farrier_visits v ON v.id = k.visit_id"
    " LEFT JOIN dental_charts d ON d.id = k.chart_id"
    " WHERE (k.kind = 'farrier' AND v.id IS NULL)"
    " OR (k.kind = 'dental' AND d.id IS NULL)"
    " OR (v.id IS NOT NULL AND v.status != 'completed')"
    " OR (d.id IS NOT NULL AND d.status != 'finalized')",
    "finalized_without_due": _COUNT + "dental_charts"
    " WHERE status = 'finalized' AND next_due_on IS NULL",
}


def farrier_metrics(store: Store) -> dict[str, object]:
    tables = (
        ("cycles", "shoeing_cycles"),
        ("visits", "farrier_visits"),
        ("charts", "dental_charts"),
        ("findings", "dental_findings"),
        ("costs", "care_costs"),
    )
    return {
        **{f"{name}_total": total(store, table) for name, table in tables},
        **{f"{name}_by_status": counts_by_status(store, table) for name, table in tables},
        "findings_by_severity": counts_by_status(store, "dental_findings", column="severity"),
        "costs_by_kind": counts_by_status(store, "care_costs", column="kind"),
        **{
            f"{s}_cost_cents": _sum(store, f"amount_cents FROM care_costs WHERE status = '{s}'")
            for s in ("recorded", "voided")
        },
        "completed_visit_cost_cents": _sum(
            store, "cost_cents FROM farrier_visits WHERE status = 'completed'"
        ),
        **invariant_counts(store, _INVARIANT_SQL),
    }
