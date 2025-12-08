"""Facility reports: overdue work, spend, metrics, and health.

Overdue is always against an explicit ``today``: live work past
its due date, scheduled inspections past their day, assets whose
periodic inspection cycle has lapsed, unsafe assets, and active
contractors whose insurance has expired or expires within
``INSURANCE_WARN_DAYS``. Spend counts recorded costs only.
See ``docs/facilities.md``.
"""

from __future__ import annotations

from hoofline.facility_assets import asset_view
from hoofline.facility_common import INSURANCE_WARN_DAYS, add_days
from hoofline.facility_contractors import contractor_view
from hoofline.facility_inspections import list_inspections, next_inspection_due
from hoofline.facility_work import list_work_orders
from hoofline.records import Page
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
                "SELECT * FROM facility_assets WHERE status != 'retired'"
                " ORDER BY ref").fetchall():
            asset = dict(row)
            if asset["condition"] == "unsafe":
                unsafe.append(asset_view(asset))
            next_due = next_inspection_due(conn, asset)
            if next_due is not None and next_due < day:
                due.append({"ref": asset["ref"], "name": asset["name"],
                            "status": asset["status"], "next_due_on": next_due})
        insurance = [contractor_view(dict(row)) for row in conn.execute(
            "SELECT * FROM facility_contractors WHERE status = 'active'"
            " AND (insurance_expires_on IS NULL OR insurance_expires_on <= ?)"
            " ORDER BY insurance_expires_on, ref", (warn_until,)).fetchall()]
    return {"today": day, "work_overdue": work,
            "work_overdue_count": work_page["total"],
            "inspections_overdue": inspections,
            "inspections_overdue_count": inspection_page["total"],
            "inspection_due": due, "inspection_due_count": len(due),
            "unsafe_assets": unsafe, "unsafe_count": len(unsafe),
            "insurance_attention": insurance,
            "insurance_attention_count": len(insurance)}
