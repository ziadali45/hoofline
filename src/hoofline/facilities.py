"""Facilities & maintenance: public facade over the facility modules.

Implementation lives in :mod:`hoofline.facility_assets`,
:mod:`hoofline.facility_contractors`, :mod:`hoofline.facility_work`,
:mod:`hoofline.facility_inspections`, :mod:`hoofline.facility_costs`,
and :mod:`hoofline.facility_report`; see ``docs/facilities.md``.
"""

from __future__ import annotations

from hoofline.facility_assets import (
    add_asset,
    get_asset,
    list_assets,
    set_asset_condition,
    set_asset_status,
)
from hoofline.facility_contractors import (
    add_contractor,
    get_contractor,
    list_contractors,
    set_contractor_insurance,
    set_contractor_status,
)
from hoofline.facility_costs import add_cost, get_cost, list_costs, void_cost
from hoofline.facility_inspections import (
    cancel_inspection,
    complete_inspection,
    get_inspection,
    list_inspections,
    next_inspection_due,
    schedule_inspection,
)
from hoofline.facility_report import (
    facility_health,
    facility_metrics,
    facility_tables_present,
    overdue_report,
    spend_report,
)
from hoofline.facility_work import (
    add_work_order,
    assign_work_order,
    cancel_work_order,
    complete_work_order,
    get_work_order,
    hold_work_order,
    list_work_orders,
    start_work_order,
    unassign_work_order,
)
from hoofline.schema.facility_migrations import (
    ASSET_CONDITIONS,
    ASSET_KINDS,
    ASSET_STATUSES,
    CONTRACTOR_STATUSES,
    COST_KINDS,
    COST_STATUSES,
    INSPECTION_KINDS,
    INSPECTION_RESULTS,
    INSPECTION_STATUSES,
    PRIORITIES,
    TRADES,
    WORK_STATUSES,
)

# Facade: every imported name above is the public surface.
__all__ = sorted(name for name in globals() if not name.startswith("_"))
