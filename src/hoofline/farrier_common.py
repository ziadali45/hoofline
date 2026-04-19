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


def joined_select(table: str, alias: str, extra: str = "") -> tuple[str, str]:
    """(from_where, select) joining horse and professional labels."""
    from_where = (f"{table} {alias} JOIN horses h ON h.id = {alias}.horse_id"
                  f" JOIN professionals p ON p.id = {alias}.professional_id")
    select = (f"SELECT {alias}.*, h.ref AS horse_ref, h.name AS horse_name,"
              f" p.ref AS professional_ref, p.name AS professional_name{extra}"
              f" FROM {from_where}")
    return from_where, select
