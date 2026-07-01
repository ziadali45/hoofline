"""Facility reports: overdue work, spend, metrics, and health.

Overdue is always against an explicit ``today``: live work past
its due date, scheduled inspections past their day, assets whose
periodic inspection cycle has lapsed, unsafe assets, and active
contractors whose insurance has expired or expires within
``INSURANCE_WARN_DAYS``. Spend counts recorded costs only.
See ``docs/facilities.md``.
"""

from __future__ import annotations

from hoofline.errors import ValidationError
from hoofline.facility_assets import asset_view
from hoofline.facility_common import INSURANCE_WARN_DAYS, add_days
from hoofline.facility_contractors import contractor_view
from hoofline.facility_inspections import list_inspections, next_inspection_due
from hoofline.facility_work import list_work_orders
from hoofline.records import (
    Page,
    counts_by_status,
    invariant_health,
    missing_health,
    total,
)
from hoofline.records import scalar_int as _sum
from hoofline.records import table_present as _table_present
from hoofline.store import Store
from hoofline.validation import parse_iso_date


def overdue_report(store: Store, *, today: str) -> dict[str, object]:
    """Everything facility-shaped that is late on ``today``."""
    day = parse_iso_date(today, "today")
    warn_until = add_days(day, INSURANCE_WARN_DAYS)
    page = Page(limit=500)
    work_page = list_work_orders(store, page=page, overdue_on=day)
    inspection_page = list_inspections(store, page=page, overdue_on=day)
    work, inspections = work_page["items"], inspection_page["items"]
    with store.transaction() as conn:
        due: list[dict[str, object]] = []
        unsafe: list[dict[str, object]] = []
        for row in conn.execute(
            "SELECT * FROM facility_assets WHERE status != 'retired' ORDER BY ref"
        ).fetchall():
            asset = dict(row)
            if asset["condition"] == "unsafe":
                unsafe.append(asset_view(asset))
            next_due = next_inspection_due(conn, asset)
            if next_due is not None and next_due < day:
                due.append(
                    {
                        "ref": asset["ref"],
                        "name": asset["name"],
                        "status": asset["status"],
                        "next_due_on": next_due,
                    }
                )
        insurance = [
            contractor_view(dict(row))
            for row in conn.execute(
                "SELECT * FROM facility_contractors WHERE status = 'active'"
                " AND (insurance_expires_on IS NULL OR insurance_expires_on <= ?)"
                " ORDER BY insurance_expires_on, ref",
                (warn_until,),
            ).fetchall()
        ]
    return {
        "today": day,
        "work_overdue": work,
        "work_overdue_count": work_page["total"],
        "inspections_overdue": inspections,
        "inspections_overdue_count": inspection_page["total"],
        "inspection_due": due,
        "inspection_due_count": len(due),
        "unsafe_assets": unsafe,
        "unsafe_count": len(unsafe),
        "insurance_attention": insurance,
        "insurance_attention_count": len(insurance),
    }


def _grouped_spend(
    store: Store, table: str, fk: str, prefix: str, window: str, start: str, end: str
) -> list[dict[str, object]]:
    """Recorded spend grouped by one joined ref/name table."""
    return [
        {
            f"{prefix}_ref": row["ref"],
            f"{prefix}_name": row["name"],
            "total_cents": int(str(row["n"])),
            "cost_count": int(str(row["c"])),
        }
        for row in store.query(
            f"SELECT x.ref, x.name, SUM(f.amount_cents) AS n, COUNT(*) AS c"
            f" FROM facility_costs f JOIN {table} x ON x.id = f.{fk}"
            f" WHERE f.{window} GROUP BY x.id ORDER BY n DESC, x.ref",
            (start, end),
        )
    ]


def _window_sum(store: Store, status: str, start: str, end: str) -> dict[str, object]:
    """Sum and count of costs with one status in the window."""
    return store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS n, COUNT(*) AS c FROM facility_costs"
        " WHERE status = ? AND incurred_on BETWEEN ? AND ?",
        (status, start, end),
    ) or {"n": 0, "c": 0}


def spend_report(store: Store, *, from_on: str, to_on: str) -> dict[str, object]:
    """Recorded spend in an inclusive window, grouped three ways.

    Voided costs never count toward spend; their total is reported
    separately so corrections stay visible.
    """
    start, end = parse_iso_date(from_on, "from_on"), parse_iso_date(to_on, "to_on")
    if end < start:
        raise ValidationError("to_on must not precede from_on", detail=end)
    window = "status = 'recorded' AND incurred_on BETWEEN ? AND ?"
    by_kind = {
        str(row["kind"]): int(str(row["n"]))
        for row in store.query(
            f"SELECT kind, SUM(amount_cents) AS n FROM facility_costs WHERE {window}"
            " GROUP BY kind ORDER BY kind",
            (start, end),
        )
    }
    by_asset = _grouped_spend(store, "facility_assets", "asset_id", "asset", window, start, end)
    by_contractor = _grouped_spend(
        store, "facility_contractors", "contractor_id", "contractor", window, start, end
    )
    totals = _window_sum(store, "recorded", start, end)
    voided = _window_sum(store, "voided", start, end)
    return {
        "from_on": start,
        "to_on": end,
        "total_cents": int(str(totals["n"])),
        "cost_count": int(str(totals["c"])),
        "voided_cents": int(str(voided["n"])),
        "by_kind": by_kind,
        "by_asset": by_asset,
        "by_contractor": by_contractor,
    }


def facility_tables_present(store: Store) -> bool:
    return _table_present(store, "facility_assets")


def facility_metrics(store: Store) -> dict[str, object]:
    """Aggregate counters, including invariant violation counts."""
    live = "status IN ('open', 'scheduled', 'in_progress', 'on_hold')"
    return {
        "assets_total": total(store, "facility_assets"),
        "assets_by_status": counts_by_status(store, "facility_assets"),
        "assets_by_kind": counts_by_status(store, "facility_assets", column="kind"),
        "assets_by_condition": counts_by_status(store, "facility_assets", column="condition"),
        "contractors_total": total(store, "facility_contractors"),
        "contractors_by_status": counts_by_status(store, "facility_contractors"),
        "work_total": total(store, "facility_work_orders"),
        "work_by_status": counts_by_status(store, "facility_work_orders"),
        "inspections_total": total(store, "facility_inspections"),
        "work_by_priority": counts_by_status(store, "facility_work_orders", column="priority"),
        "work_open_urgent": total(
            store, f"facility_work_orders WHERE priority = 'urgent' AND {live}"
        ),
        "inspections_by_status": counts_by_status(store, "facility_inspections"),
        "inspections_failed": total(store, "facility_inspections WHERE result = 'fail'"),
        "costs_recorded_cents": _sum(
            store, "SELECT SUM(amount_cents) AS n FROM facility_costs WHERE status = 'recorded'"
        ),
        "costs_voided_cents": _sum(
            store, "SELECT SUM(amount_cents) AS n FROM facility_costs WHERE status = 'voided'"
        ),
        "estimated_open_cents": _sum(
            store, f"SELECT SUM(estimated_cents) AS n FROM facility_work_orders WHERE {live}"
        ),
        "unsafe_not_out_of_service": total(
            store,
            "facility_assets WHERE condition = 'unsafe'"
            " AND status NOT IN ('out_of_service', 'retired')",
        ),
        **{name: _sum(store, sql) for name, sql in _INVARIANT_SQL.items()},
    }


_COUNT = "SELECT COUNT(*) AS n FROM "
_INVARIANT_SQL = {
    "cost_asset_mismatch": _COUNT + "facility_costs f JOIN facility_work_orders w"
    " ON w.id = f.work_order_id WHERE f.asset_id != w.asset_id",
    "cost_contractor_mismatch": _COUNT + "facility_costs f JOIN facility_work_orders w"
    " ON w.id = f.work_order_id WHERE f.contractor_id IS NOT NULL"
    " AND w.contractor_id IS NOT NULL AND f.contractor_id != w.contractor_id",
    "double_live_inspections": _COUNT + "(SELECT asset_id, kind FROM facility_inspections"
    " WHERE status = 'scheduled' GROUP BY asset_id, kind HAVING COUNT(*) > 1)",
    "live_work_on_retired": _COUNT + "facility_work_orders w"
    " JOIN facility_assets a ON a.id = w.asset_id WHERE a.status = 'retired'"
    " AND w.status IN ('open', 'scheduled', 'in_progress', 'on_hold')",
    "assigned_suspended": _COUNT + "facility_work_orders w JOIN facility_contractors c"
    " ON c.id = w.contractor_id WHERE c.status != 'active'"
    " AND w.status IN ('scheduled', 'in_progress', 'on_hold')",
    "insurance_gap_assigned": _COUNT + "facility_work_orders w"
    " JOIN facility_contractors c ON c.id = w.contractor_id"
    " WHERE w.status IN ('scheduled', 'in_progress', 'on_hold')"
    " AND (c.insurance_expires_on IS NULL OR c.insurance_expires_on < w.scheduled_on)",
}
_INVARIANTS = (*_INVARIANT_SQL, "unsafe_not_out_of_service")


def facility_health(store: Store, *, today: str) -> dict[str, object]:
    """Broken invariants are errors; overdue/unsafe/insurance
    attention are warnings. See docs/facilities.md."""
    if not facility_tables_present(store):
        return missing_health("facilities", status="error")
    metrics = facility_metrics(store)
    broken = invariant_health("facility", metrics, _INVARIANTS)
    if broken is not None:
        return {**broken, "metrics": metrics}
    overdue = overdue_report(store, today=today)
    counts = {
        key: int(str(overdue[key]))
        for key in (
            "work_overdue_count",
            "inspections_overdue_count",
            "inspection_due_count",
            "unsafe_count",
            "insurance_attention_count",
        )
    }
    detail = (
        f"{metrics['assets_total']} assets, {metrics['work_open_urgent']} urgent"
        f" open, {counts['work_overdue_count']} work overdue,"
        f" {counts['inspections_overdue_count']} inspections overdue,"
        f" {counts['inspection_due_count']} cycles lapsed,"
        f" {counts['unsafe_count']} unsafe,"
        f" {counts['insurance_attention_count']} insurance attention"
    )
    warn = any(counts.values())
    return {"status": "warn" if warn else "ok", "detail": detail, "metrics": metrics}
