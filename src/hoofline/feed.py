"""Feed, hay, and bedding stock: public facade over the stock modules.

Implementation lives in :mod:`hoofline.stock` (items),
:mod:`hoofline.stock_movements` (ledger), :mod:`hoofline.feed_plans`
(plans and daily issue), and :mod:`hoofline.stock_counts` (counts
and metrics). This module re-exports the whole surface so callers
have one import; see ``docs/feed-stock.md`` for the rules.
"""

from __future__ import annotations

from hoofline.feed_plans import (
    MAX_MEALS_PER_DAY,
    PLAN_STATUSES,
    PLAN_TRANSITIONS,
    PlanItemInput,
    activate_plan,
    create_plan,
    get_plan,
    issue_day,
    list_plans,
    set_plan,
)
from hoofline.stock import (
    ITEM_KINDS,
    ITEM_STATUSES,
    ITEM_TRANSITIONS,
    ITEM_UNITS,
    MAX_QTY_X100,
    MOVEMENT_KINDS,
    add_item,
    get_item,
    list_items,
    round_half_up_div,
)
from hoofline.stock_counts import count_stock, list_counts, stock_metrics
from hoofline.stock_movements import (
    adjust,
    discontinue_item,
    issue,
    list_movements,
    on_hand,
    receive,
    reorder_list,
    waste,
)

__all__ = [
    "ITEM_KINDS",
    "ITEM_STATUSES",
    "ITEM_TRANSITIONS",
    "ITEM_UNITS",
    "MAX_MEALS_PER_DAY",
    "MAX_QTY_X100",
    "MOVEMENT_KINDS",
    "PLAN_STATUSES",
    "PLAN_TRANSITIONS",
    "PlanItemInput",
    "activate_plan",
    "add_item",
    "adjust",
    "count_stock",
    "create_plan",
    "discontinue_item",
    "get_item",
    "get_plan",
    "issue",
    "issue_day",
    "list_counts",
    "list_items",
    "list_movements",
    "list_plans",
    "on_hand",
    "receive",
    "reorder_list",
    "round_half_up_div",
    "set_plan",
    "stock_metrics",
    "waste",
]
