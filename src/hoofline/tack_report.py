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
from hoofline.tack_common import item_view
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
