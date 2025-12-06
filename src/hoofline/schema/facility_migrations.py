"""Facilities & maintenance migrations 105-109 (depth group G19).

Assets (``AST-``) are the physical yard: buildings, fencing,
plumbing, electrics, machinery, and surfaces. Contractors
(``CTR-``) carry a trade, an hourly rate, and an insurance expiry
that gates assignment. Work orders (``WOR-``) move
open/scheduled/in_progress/on_hold to completed or cancelled
against one asset and optionally one contractor. Inspections
(``INSP-``) are scheduled per asset and kind, at most one live
per pair, and a failure can raise a work order. Costs (``CST-``)
are recorded/voided USD-cent lines pinned to an asset and
optionally to the work order and contractor that caused them.
Money is integer USD cents, dates are yard-local ``YYYY-MM-DD``,
and timestamps are UTC ISO with ``Z``. See ``docs/facilities.md``.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table

FACILITY_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        105,
        "facility_assets",
        _table(
            "facility_assets",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL CHECK (kind IN ('building', 'fencing', "
            "'plumbing', 'electrical', 'machinery', 'surface', 'other')), "
            "name TEXT NOT NULL, location TEXT NOT NULL, "
            "condition TEXT NOT NULL DEFAULT 'good' "
            "CHECK (condition IN ('good', 'fair', 'poor', 'unsafe')), "
            "status TEXT NOT NULL DEFAULT 'active' CHECK (status IN "
            "('active', 'maintenance', 'out_of_service', 'retired')), "
            "installed_on TEXT NOT NULL, "
            "purchase_cents INTEGER NOT NULL CHECK (purchase_cents >= 0), "
            "replacement_cents INTEGER NOT NULL CHECK (replacement_cents >= 0), "
            "inspection_interval_days INTEGER "
            "CHECK (inspection_interval_days IS NULL "
            "OR inspection_interval_days BETWEEN 1 AND 3650), "
            "status_note TEXT, " + _META + ", "
            "CHECK (status != 'out_of_service' OR status_note IS NOT NULL), "
            "CHECK (condition != 'unsafe' OR status IN ('out_of_service', 'retired'))",
            "CREATE INDEX idx_facility_assets_status "
            "ON facility_assets (status, kind, name)",
            "CREATE INDEX idx_facility_assets_location "
            "ON facility_assets (location, status)",
            "CREATE INDEX idx_facility_assets_condition "
            "ON facility_assets (condition, kind)",
        ),
    ),
    Migration(
        106,
        "facility_contractors",
        _table(
            "facility_contractors",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, "
            "trade TEXT NOT NULL CHECK (trade IN ('general', 'building', "
            "'fencing', 'plumbing', 'electrical', 'machinery', 'surface', 'other')), "
            "email TEXT, phone TEXT, "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'suspended', 'archived')), "
            "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
            "insurance_expires_on TEXT, license_no TEXT, " + _META,
            "CREATE UNIQUE INDEX idx_facility_contractors_email "
            "ON facility_contractors (email) WHERE email IS NOT NULL",
            "CREATE INDEX idx_facility_contractors_status "
            "ON facility_contractors (status, trade, name)",
            "CREATE INDEX idx_facility_contractors_insurance "
            "ON facility_contractors (insurance_expires_on, status)",
        ),
    ),
)
