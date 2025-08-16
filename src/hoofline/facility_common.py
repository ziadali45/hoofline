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

from hoofline.errors import ConflictError, ValidationError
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
