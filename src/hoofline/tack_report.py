"""Tack reports: overdue work, depreciated value, health, metrics.

Overdue means, for an explicit ``today``: a saddle whose fit check
due date (last fit check + 180 days, else purchase + 180 days) is
before today, or an unreturned loan whose ``due_on`` is before
today. Due today is not overdue. Retired/lost saddles drop out of
the fit list. Value is straight-line over 60 months (see
tack_common.depreciated_cents); retired/lost items are listed with
their value but excluded from the yard total. See docs/tack.md.
"""

from __future__ import annotations

from hoofline.records import counts_by_status, invariant_health, missing_health
from hoofline.records import scalar_int as _sum
from hoofline.records import table_present as table_present
from hoofline.records import total as total
from hoofline.store import Store
from hoofline.tack_common import age_months, depreciated_cents, item_view
from hoofline.tack_loans import loan_view
from hoofline.tack_maintenance import next_fit_due
from hoofline.validation import parse_iso_date


def overdue_report(store: Store, *, today: str) -> dict[str, object]:
    """Saddles past fit due and loans past due, for explicit today."""
    day = parse_iso_date(today, "today")
    fit: list[dict[str, object]] = []
    with store.transaction() as conn:
        saddles = conn.execute(
            "SELECT * FROM tack_items WHERE kind = 'saddle'"
            " AND status NOT IN ('retired', 'lost') ORDER BY ref"
        ).fetchall()
        for row in saddles:
            item = dict(row)
            due = next_fit_due(conn, item)
            if due is not None and due < day:
                fit.append(
                    {
                        "ref": str(item["ref"]),
                        "name": str(item["name"]),
                        "status": str(item["status"]),
                        "fit_due_on": due,
                    }
                )
        loans = conn.execute(
            "SELECT * FROM tack_loans WHERE returned_at IS NULL AND due_on < ? ORDER BY due_on, id",
            (day,),
        ).fetchall()
        overdue_loans = [loan_view(conn, dict(row), today=day) for row in loans]
        repair = [
            item_view(conn, dict(row))
            for row in conn.execute(
                "SELECT * FROM tack_items WHERE status = 'repair' ORDER BY ref"
            ).fetchall()
        ]
    return {
        "today": day,
        "fit_overdue": fit,
        "fit_overdue_count": len(fit),
        "loans_overdue": overdue_loans,
        "loans_overdue_count": len(overdue_loans),
        "in_repair": repair,
        "in_repair_count": len(repair),
    }


def value_report(store: Store, *, on: str) -> dict[str, object]:
    """Depreciated value per item on a date, straight-line 60 months.

    Every item is listed; ``total_value_cents`` counts only live
    items (not retired/lost), ``yard_value_cents`` only yard-owned
    live items, so owner tack never inflates the yard's books.
    Items bought after ``on`` are a validation error via age maths.
    """
    day = parse_iso_date(on, "on")
    items: list[dict[str, object]] = []
    with store.transaction() as conn:
        rows = conn.execute("SELECT * FROM tack_items ORDER BY ref").fetchall()
        for row in rows:
            item = dict(row)
            view = item_view(conn, item)
            view["age_months"] = age_months(str(item["purchased_on"]), day)
            view["value_cents"] = depreciated_cents(
                int(str(item["purchase_cents"])), str(item["purchased_on"]), day
            )
            items.append(view)
    live = [i for i in items if i["status"] not in ("retired", "lost")]
    yard = [i for i in live if i["owner_ref"] is None]
    return {
        "on": day,
        "items": items,
        "item_count": len(items),
        "total_purchase_cents": sum(int(str(i["purchase_cents"])) for i in live),
        "total_value_cents": sum(int(str(i["value_cents"])) for i in live),
        "yard_value_cents": sum(int(str(i["value_cents"])) for i in yard),
    }


def tack_tables_present(store: Store) -> bool:
    return table_present(store, "tack_items")


def tack_metrics(store: Store) -> dict[str, object]:
    """Aggregate tack counters for health/metrics reporting."""
    return {
        "items_total": total(store, "tack_items"),
        "items_by_status": counts_by_status(store, "tack_items"),
        "items_by_kind": counts_by_status(store, "tack_items", column="kind"),
        "items_by_condition": counts_by_status(store, "tack_items", column="condition"),
        "yard_owned": total(store, "tack_items WHERE owner_id IS NULL"),
        "assignments_total": total(store, "tack_assignments"),
        "assignments_active": total(store, "tack_assignments WHERE to_date IS NULL"),
        "maintenance_total": total(store, "tack_maintenance"),
        "maintenance_cost_cents": _sum(store, "SELECT SUM(cost_cents) AS n FROM tack_maintenance"),
        "checks_total": total(store, "tack_checks"),
        "checks_failed": total(store, "tack_checks WHERE result = 'fail'"),
        "loans_total": total(store, "tack_loans"),
        "loans_active": total(store, "tack_loans WHERE returned_at IS NULL"),
        "purchase_cents": _sum(
            store,
            "SELECT SUM(purchase_cents) AS n FROM tack_items"
            " WHERE status NOT IN ('retired', 'lost')",
        ),
        "double_active_assignments": _sum(store, _DOUBLE_ASSIGNMENTS),
        "double_active_loans": _sum(store, _DOUBLE_LOANS),
        "repair_mismatch": total(
            store, "tack_items WHERE (condition = 'repair') != (status = 'repair')"
        ),
        "in_use_without_assignment": total(store, _IN_USE_ORPHAN),
        "stored_with_assignment": total(store, _STORED_ASSIGNED),
    }


_INVARIANTS = (
    "double_active_assignments",
    "double_active_loans",
    "repair_mismatch",
    "in_use_without_assignment",
    "stored_with_assignment",
)


def tack_health(store: Store, *, today: str) -> dict[str, object]:
    """Invariant status/detail for the top-level health report.

    Broken invariants (direct database edits) are errors; overdue
    fit checks or loans are warnings, repair backlog is detail.
    """
    if not tack_tables_present(store):
        return missing_health("tack", status="error")
    metrics = tack_metrics(store)
    broken = invariant_health("tack", metrics, _INVARIANTS)
    if broken is not None:
        return {**broken, "metrics": metrics}
    overdue = overdue_report(store, today=today)
    fit, loans = int(str(overdue["fit_overdue_count"])), int(str(overdue["loans_overdue_count"]))
    detail = (
        f"{metrics['items_total']} items, {metrics['assignments_active']} assigned, "
        f"{metrics['loans_active']} on loan, {overdue['in_repair_count']} in repair, "
        f"{fit} fit overdue, {loans} loans overdue"
    )
    return {"status": "warn" if fit or loans else "ok", "detail": detail, "metrics": metrics}


_DOUBLE_ASSIGNMENTS = (
    "SELECT COUNT(*) AS n FROM (SELECT item_id FROM tack_assignments"
    " WHERE to_date IS NULL GROUP BY item_id HAVING COUNT(*) > 1)"
)
_DOUBLE_LOANS = (
    "SELECT COUNT(*) AS n FROM (SELECT item_id FROM tack_loans"
    " WHERE returned_at IS NULL GROUP BY item_id HAVING COUNT(*) > 1)"
)
_IN_USE_ORPHAN = (
    "tack_items t WHERE t.status = 'in_use' AND NOT EXISTS (SELECT 1"
    " FROM tack_assignments a WHERE a.item_id = t.id AND a.to_date IS NULL)"
)
_STORED_ASSIGNED = (
    "tack_items t WHERE t.status != 'in_use' AND EXISTS (SELECT 1"
    " FROM tack_assignments a WHERE a.item_id = t.id AND a.to_date IS NULL)"
)
