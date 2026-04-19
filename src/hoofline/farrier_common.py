"""Farrier/shoeing/dental helpers (120-124); see ``docs/farrier.md``."""

from __future__ import annotations

import sqlite3
from functools import partial

from hoofline.errors import ConflictError, ValidationError
from hoofline.facility_common import (
    before_filter,
    count,
    insert,
    list_joined,
    positive_cents,
    require_status,
    required_note,
    sum_cents,
    window_filter,
)
from hoofline.facility_common import fetch_joined as _fetch_joined
from hoofline.facility_common import get_joined as _get_joined
from hoofline.facility_common import move as _move
from hoofline.records import fetch_by_ref
from hoofline.store import domain_audit
from hoofline.validation import require_int

__all__ = ["before_filter", "count", "insert", "list_joined", "positive_cents",
           "require_status", "required_note", "sum_cents", "window_filter"]

CYCLE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("paused", "ended"), "paused": ("active", "ended"), "ended": ()}
VISIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("completed", "cancelled", "no_show"),
    "completed": (), "cancelled": (), "no_show": ()}
CHART_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("finalized", "voided"), "finalized": ("voided",), "voided": ()}
FINDING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("resolved",), "resolved": ()}
DUE_WARN_DAYS, OVERDUE_GRACE_DAYS = 7, 0

audit = domain_audit("farrier")

_TABLES = {"shoeing cycle": "shoeing_cycles", "farrier visit": "farrier_visits",
           "dental chart": "dental_charts", "dental finding": "dental_findings",
           "care cost": "care_costs", "horse": "horses",
           "professional": "professionals"}
_MOVES = {"shoeing cycle": ("shoeing_cycles", CYCLE_TRANSITIONS),
          "farrier visit": ("farrier_visits", VISIT_TRANSITIONS),
          "dental chart": ("dental_charts", CHART_TRANSITIONS),
          "dental finding": ("dental_findings", FINDING_TRANSITIONS)}
fetch_joined = partial(_fetch_joined, tables=_TABLES)
get_joined = partial(_get_joined, tables=_TABLES)
move = partial(_move, moves=_MOVES, audit=audit)
