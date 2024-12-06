"""Combined health due list and aggregate metrics (group 7).

``health_due`` merges vaccination, worming, and completed-visit
next-due dates into one sorted list. ``health_metrics`` feeds the
top-level health report: overdue programmes are a warning there,
never silently dropped. ``today`` is always explicit here; the CLI
and health report pass the current UTC date and say so.
"""

from __future__ import annotations

from datetime import timedelta

from hoofline.health_common import total, window_days, yard_date
from hoofline.health_common import horse_id as _horse_id
from hoofline.store import Store
from hoofline.vaccinations import vacc_due, worm_due


def health_due(
    store: Store, *, today: str, window_days_value: int, horse_id: int | None = None
) -> dict[str, object]:
    """Everything due by ``today + window`` (inclusive), sorted."""
    day = yard_date(today, "today")
    window = window_days(window_days_value)
    items = vacc_due(store, today=today, window_days=window, horse_id=horse_id)
    items += worm_due(store, today=today, window_days=window, horse_id=horse_id)
    horizon = (day + timedelta(days=window)).isoformat()
    sql = ("SELECT * FROM visits WHERE status = 'completed'"
           " AND next_due_on IS NOT NULL AND next_due_on <= ?")
    params: tuple[object, ...] = (horizon,)
    if horse_id is not None:
        sql += " AND horse_id = ?"
        params += (_horse_id(horse_id),)
    for row in store.query(sql, params):
        due = yard_date(str(row["next_due_on"]), "next_due_on")
        items.append({
            "programme_kind": "visit",
            "horse_id": int(str(row["horse_id"])),
            "visit_ref": str(row["ref"]),
            "kind": str(row["kind"]),
            "next_due_on": str(row["next_due_on"]),
            "days_until_due": (due - day).days,
            "overdue": due < day,
        })
    items.sort(key=lambda item: (str(item["next_due_on"]), int(str(item["horse_id"]))))
    return {
        "today": today,
        "window_days": window,
        "items": items,
        "total": len(items),
        "overdue": sum(1 for item in items if item["overdue"]),
    }
