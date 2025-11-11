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

__all__ = [
    "add_asset", "add_contractor", "add_cost", "get_asset", "get_contractor",
    "get_cost", "list_assets", "list_contractors", "list_costs",
    "set_asset_condition", "set_asset_status", "set_contractor_insurance",
    "set_contractor_status", "void_cost",
]
