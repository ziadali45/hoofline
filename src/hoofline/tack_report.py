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
            " AND status NOT IN ('retired', 'lost') ORDER BY ref").fetchall()
        for row in saddles:
            item = dict(row)
            due = next_fit_due(conn, item)
            if due is not None and due < day:
                fit.append({"ref": str(item["ref"]), "name": str(item["name"]),
                            "status": str(item["status"]), "fit_due_on": due})
        loans = conn.execute(
            "SELECT * FROM tack_loans WHERE returned_at IS NULL AND due_on < ?"
            " ORDER BY due_on, id", (day,)).fetchall()
        overdue_loans = [loan_view(conn, dict(row), today=day) for row in loans]
        repair = [item_view(conn, dict(row)) for row in conn.execute(
            "SELECT * FROM tack_items WHERE status = 'repair' ORDER BY ref").fetchall()]
    return {"today": day, "fit_overdue": fit, "fit_overdue_count": len(fit),
            "loans_overdue": overdue_loans, "loans_overdue_count": len(overdue_loans),
            "in_repair": repair, "in_repair_count": len(repair)}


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
                int(str(item["purchase_cents"])), str(item["purchased_on"]), day)
            items.append(view)
    live = [i for i in items if i["status"] not in ("retired", "lost")]
    yard = [i for i in live if i["owner_ref"] is None]
    return {"on": day, "items": items, "item_count": len(items),
            "total_purchase_cents": sum(int(str(i["purchase_cents"])) for i in live),
            "total_value_cents": sum(int(str(i["value_cents"])) for i in live),
            "yard_value_cents": sum(int(str(i["value_cents"])) for i in yard)}
