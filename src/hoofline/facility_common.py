"""Shared helpers for facilities & maintenance (migrations 105-109).

Money is integer USD cents; dates are yard-local ``YYYY-MM-DD``
and timestamps UTC ISO with ``Z``. Every mutation runs in a
``BEGIN IMMEDIATE`` transaction (``Store.transaction``) with its
audit entry in the same commit, and names its actor. Enum tuples
come from the migration module so the DDL CHECKs and the service
validation can never drift. See ``docs/facilities.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from hoofline.errors import ConflictError
from hoofline.records import check_transition, fetch_by_ref, ref_name
from hoofline.records import meta_view as meta
from hoofline.schema.facility_migrations import (
    ASSET_CONDITIONS, ASSET_KINDS, ASSET_STATUSES, CONTRACTOR_STATUSES,
    COST_KINDS, COST_STATUSES, INSPECTION_KINDS, INSPECTION_RESULTS,
    INSPECTION_STATUSES, PRIORITIES, TRADES, WORK_STATUSES,
)
from hoofline.store import domain_audit
from hoofline.validation import parse_iso_date

__all__ = [
    "ASSET_CONDITIONS", "ASSET_KINDS", "ASSET_STATUSES", "CONTRACTOR_STATUSES",
    "COST_KINDS", "COST_STATUSES", "INSPECTION_KINDS", "INSPECTION_RESULTS",
    "INSPECTION_STATUSES", "PRIORITIES", "TRADES", "WORK_STATUSES",
    "check_transition", "meta",
]

# Explicit state machines: any pair not listed is a ConflictError.
ASSET_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("maintenance", "out_of_service", "retired"),
    "maintenance": ("active", "out_of_service", "retired"),
    "out_of_service": ("maintenance", "active", "retired"), "retired": (),
}
CONTRACTOR_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "archived"), "suspended": ("active", "archived"),
    "archived": (),
}
WORK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("scheduled", "cancelled"),
    "scheduled": ("open", "in_progress", "cancelled"),
    "in_progress": ("on_hold", "completed", "cancelled"),
    "on_hold": ("in_progress", "cancelled"), "completed": (), "cancelled": (),
}
WORK_LIVE = ("open", "scheduled", "in_progress", "on_hold")
INSURANCE_WARN_DAYS, FAIL_DUE_DAYS = 30, 7


audit = domain_audit("facility")

_TABLES = {
    "facility asset": "facility_assets", "contractor": "facility_contractors",
    "work order": "facility_work_orders", "inspection": "facility_inspections",
    "facility cost": "facility_costs",
}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    return fetch_by_ref(conn, _TABLES, entity, ref)


def asset_label(conn: sqlite3.Connection, asset_id: object) -> tuple[str | None, str | None]:
    """``(ref, name)`` for an asset id, for child-record views."""
    return ref_name(conn, "facility_assets", asset_id)


def contractor_label(conn: sqlite3.Connection,
                     contractor_id: object) -> tuple[str | None, str | None]:
    """``(ref, name)`` for a contractor id; ``(None, None)`` unassigned."""
    if contractor_id is None:
        return None, None
    return ref_name(conn, "facility_contractors", contractor_id)


def add_days(day: str, days: int) -> str:
    """ISO date ``days`` after ``day`` (negative moves backwards)."""
    base = date.fromisoformat(parse_iso_date(day, "day"))
    return (base + timedelta(days=days)).isoformat()


def days_between(start: str, end: str) -> int:
    """Signed whole days from ``start`` to ``end``."""
    first = date.fromisoformat(parse_iso_date(start, "start"))
    last = date.fromisoformat(parse_iso_date(end, "end"))
    return (last - first).days


def check_contractor_assignable(contractor: dict[str, object], scheduled_on: str) -> None:
    """Active contractor whose insurance covers the scheduled day.

    Suspended/archived contractors take no new work, and insurance
    expiring before the scheduled day refuses the assignment; a
    missing expiry means no insurance on file and also refuses.
    """
    if contractor["status"] != "active":
        raise ConflictError(f"{contractor['status']} contractor cannot take work",
                            detail=str(contractor["ref"]))
    expires = contractor["insurance_expires_on"]
    if expires is None or str(expires) < scheduled_on:
        raise ConflictError("contractor insurance does not cover scheduled_on",
                            detail=str(contractor["ref"]))
