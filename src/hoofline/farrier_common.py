"""Farrier/shoeing/dental helpers (120-124); see ``docs/farrier.md``."""

from __future__ import annotations

import sqlite3
from functools import partial

from hoofline import facility_common as _fc
from hoofline.errors import ConflictError, ValidationError
from hoofline.records import fetch_by_ref
from hoofline.store import domain_audit
from hoofline.validation import require_int

before_filter, count, exists, insert = _fc.before_filter, _fc.count, _fc.exists, _fc.insert
joined_select, list_joined = _fc.joined_select, _fc.list_joined
positive_cents, require_status = _fc.positive_cents, _fc.require_status
required_note, sum_cents, window_filter = _fc.required_note, _fc.sum_cents, _fc.window_filter
_create_row, _fetch_joined = _fc.create_row, _fc.fetch_joined
_get_joined, _move = _fc.get_joined, _fc.move

__all__ = [
    "before_filter",
    "count",
    "exists",
    "insert",
    "joined_select",
    "list_joined",
    "positive_cents",
    "require_status",
    "required_note",
    "sum_cents",
    "window_filter",
]

CYCLE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("paused", "ended"),
    "paused": ("active", "ended"),
    "ended": (),
}
VISIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("completed", "cancelled", "no_show"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
CHART_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("finalized", "voided"),
    "finalized": ("voided",),
    "voided": (),
}
FINDING_TRANSITIONS: dict[str, tuple[str, ...]] = {"open": ("resolved",), "resolved": ()}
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
create = partial(_create_row, audit=audit)


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    return fetch_by_ref(conn, _TABLES, entity, ref)


def check_horse(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """A live horse for new farrier/dental work; deceased refuses."""
    horse = fetch_ref(conn, "horse", ref)
    if horse["status"] == "deceased":
        raise ConflictError("deceased horse takes no farrier or dental work",
                            detail=ref)
    return horse


def check_pro(conn: sqlite3.Connection, ref: str, kind: str) -> dict[str, object]:
    """An active professional of exactly ``kind`` (farrier/dentist)."""
    pro = fetch_ref(conn, "professional", ref)
    if pro["kind"] != kind:
        raise ConflictError(f"professional is a {pro['kind']}, not a {kind}",
                            detail=ref)
    if pro["status"] != "active":
        raise ConflictError(f"{pro['status']} {kind} takes no new work", detail=ref)
    return pro


def interval(value: int, field: str, low: int, high: int) -> int:
    """A whole-day interval inside its domain bounds, never clamped."""
    days = require_int(value, field)
    if not low <= days <= high:
        raise ValidationError(f"{field} must be between {low} and {high}",
                              detail=str(days))
    return days

