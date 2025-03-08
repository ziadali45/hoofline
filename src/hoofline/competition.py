"""Competitions & entries: public facade over the group modules.

Implementation lives in :mod:`hoofline.competitions`,
:mod:`hoofline.competition_classes`, :mod:`hoofline.competition_entries`,
:mod:`hoofline.competition_results`, :mod:`hoofline.competition_fees`,
and :mod:`hoofline.competition_report`; see ``docs/competitions.md``.
"""

from __future__ import annotations

from hoofline.competition_classes import (
    add_class, get_class, list_classes, set_class_capacity, set_class_fee
)
from hoofline.competition_common import (
    COMPETITION_STATUSES, COMPETITION_TRANSITIONS, ENTRY_STATUSES, ENTRY_TRANSITIONS,
    FEE_STATUSES, RESULT_OUTCOMES, refund_bp_for, refund_cents_for
)
from hoofline.competition_entries import (
    add_entry, get_entry, list_entries, start_entry, withdraw_entry
)
from hoofline.competitions import (
    cancel_competition, create_competition, get_competition, list_competitions,
    transition_competition, update_competition
)

__all__ = [
    "COMPETITION_STATUSES", "COMPETITION_TRANSITIONS", "ENTRY_STATUSES", "ENTRY_TRANSITIONS",
    "FEE_STATUSES", "RESULT_OUTCOMES", "add_class", "add_entry", "cancel_competition",
    "create_competition", "get_class", "get_competition", "get_entry", "list_classes",
    "list_competitions", "list_entries", "refund_bp_for", "refund_cents_for",
    "set_class_capacity", "set_class_fee", "start_entry", "transition_competition",
    "update_competition", "withdraw_entry"
]
