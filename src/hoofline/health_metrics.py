"""Combined health due list and aggregate metrics (group 7).

``health_due`` merges vaccination, worming, and completed-visit
next-due dates into one sorted list. ``health_metrics`` feeds the
top-level health report: overdue programmes are a warning there,
never silently dropped. ``today`` is always explicit here; the CLI
and health report pass the current UTC date and say so.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from hoofline.health_common import horse_id as _horse_id
from hoofline.health_common import total, yard_date
from hoofline.health_common import window_days as _window_days
from hoofline.store import Store
from hoofline.vaccinations import vacc_due, worm_due


def health_due(
    store: Store, *, today: str, window_days: int, horse_id: int | None = None
) -> dict[str, object]:
    """Everything due by ``today + window`` (inclusive), sorted."""
    day = yard_date(today, "today")
    window = _window_days(window_days)
    items = vacc_due(store, today=today, window_days=window, horse_id=horse_id)
    items += worm_due(store, today=today, window_days=window, horse_id=horse_id)
    horizon = (day + timedelta(days=window)).isoformat()
    sql = (
        "SELECT * FROM visits WHERE status = 'completed'"
        " AND next_due_on IS NOT NULL AND next_due_on <= ?"
    )
    params: tuple[object, ...] = (horizon,)
    if horse_id is not None:
        sql += " AND horse_id = ?"
        params += (_horse_id(horse_id),)
    for row in store.query(sql, params):
        due = yard_date(str(row["next_due_on"]), "next_due_on")
        items.append(
            {
                "programme_kind": "visit",
                "horse_id": int(str(row["horse_id"])),
                "visit_ref": str(row["ref"]),
                "kind": str(row["kind"]),
                "next_due_on": str(row["next_due_on"]),
                "days_until_due": (due - day).days,
                "overdue": due < day,
            }
        )
    items.sort(key=lambda item: (str(item["next_due_on"]), int(str(item["horse_id"]))))
    return {
        "today": today,
        "window_days": window,
        "items": items,
        "total": len(items),
        "overdue": sum(1 for item in items if item["overdue"]),
    }


def _overdue(store: Store, table: str, today: str) -> int:
    return total(store, f"{table} WHERE status = 'active' AND next_due_on < ?", (today,))


def health_metrics(store: Store, *, today: str) -> dict[str, object]:
    """Aggregate counters for the health report and ``health metrics``."""
    yard_date(today, "today")
    visit_rows = store.query("SELECT status, COUNT(*) AS n FROM visits GROUP BY status")
    by_status = {str(r["status"]): int(str(r["n"])) for r in visit_rows}
    cost_row = store.query_one(
        "SELECT COALESCE(SUM(cost_cents), 0) AS s FROM visits WHERE status = 'completed'"
    )
    pending_row = store.query_one(
        "SELECT COALESCE(SUM(billed_cents), 0) AS s FROM visits"
        " WHERE billing_status = 'pending_invoice'"
    )
    return {
        "today": today,
        "professionals_active": total(store, "professionals WHERE status = 'active'"),
        "professionals_archived": total(store, "professionals WHERE status = 'archived'"),
        "visits_by_status": by_status,
        "visits_total": sum(by_status.values()),
        "completed_cost_cents": int(str(cost_row["s"])) if cost_row else 0,
        "pending_invoice_cents": int(str(pending_row["s"])) if pending_row else 0,
        "health_events_total": total(store, "health_events"),
        "vacc_programmes_active": total(store, "vaccination_programmes WHERE status = 'active'"),
        "worm_programmes_active": total(store, "worming_programmes WHERE status = 'active'"),
        "vacc_overdue": _overdue(store, "vaccination_programmes", today),
        "worm_overdue": _overdue(store, "worming_programmes", today),
        "vacc_records_total": total(store, "vaccination_records"),
        "worm_records_total": total(store, "worming_records"),
    }


def utc_today() -> str:
    """Current UTC date; callers echo it in payloads."""
    return datetime.now(timezone.utc).date().isoformat()


def health_check(store: Store) -> tuple[str, str]:
    """(status, detail) for the top-level health report, UTC today."""
    today = utc_today()
    metrics = health_metrics(store, today=today)
    overdue = int(str(metrics["vacc_overdue"])) + int(str(metrics["worm_overdue"]))
    detail = (
        f"{metrics['professionals_active']} professionals, "
        f"{metrics['visits_total']} visits, {overdue} programmes overdue, "
        f"pending invoice {metrics['pending_invoice_cents']} USD cents"
    )
    return ("warn" if overdue else "ok"), detail
