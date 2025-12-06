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

from hoofline.schema.base import _META, Migration, _table, index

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
            index("idx_facility_assets_status", "facility_assets", "status, kind, name"),
            index("idx_facility_assets_location", "facility_assets", "location, status"),
            index("idx_facility_assets_condition", "facility_assets", "condition, kind"),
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
            index("idx_facility_contractors_email", "facility_contractors", "email",
                  unique=True, where="email IS NOT NULL"),
            index("idx_facility_contractors_status", "facility_contractors",
                  "status, trade, name"),
            index("idx_facility_contractors_insurance", "facility_contractors",
                  "insurance_expires_on, status"),
        ),
    ),
    Migration(
        107,
        "facility_work_orders",
        _table(
            "facility_work_orders",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "asset_id INTEGER NOT NULL REFERENCES facility_assets (id), "
            "contractor_id INTEGER REFERENCES facility_contractors (id), "
            "title TEXT NOT NULL, description TEXT, "
            "priority TEXT NOT NULL DEFAULT 'normal' "
            "CHECK (priority IN ('low', 'normal', 'high', 'urgent')), "
            "status TEXT NOT NULL DEFAULT 'open' CHECK (status IN "
            "('open', 'scheduled', 'in_progress', 'on_hold', 'completed', 'cancelled')), "
            "scheduled_on TEXT, due_on TEXT NOT NULL, "
            "started_at TEXT, completed_at TEXT, "
            "completion_note TEXT, cancel_reason TEXT, "
            "estimated_cents INTEGER NOT NULL CHECK (estimated_cents >= 0), "
            + _META + ", "
            "CHECK (scheduled_on IS NULL OR due_on >= scheduled_on), "
            "CHECK (status != 'scheduled' OR "
            "(scheduled_on IS NOT NULL AND contractor_id IS NOT NULL)), "
            "CHECK (status NOT IN ('in_progress', 'on_hold', 'completed') "
            "OR started_at IS NOT NULL), "
            "CHECK ((status = 'completed') = (completed_at IS NOT NULL)), "
            "CHECK (status != 'completed' OR completion_note IS NOT NULL), "
            "CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL))",
            index("idx_facility_work_asset", "facility_work_orders", "asset_id, status, due_on"),
            index("idx_facility_work_contractor", "facility_work_orders",
                  "contractor_id, status, scheduled_on"),
            index("idx_facility_work_due", "facility_work_orders", "status, priority, due_on"),
        ),
    ),
    Migration(
        108,
        "facility_inspections",
        _table(
            "facility_inspections",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "asset_id INTEGER NOT NULL REFERENCES facility_assets (id), "
            "work_order_id INTEGER REFERENCES facility_work_orders (id), "
            "kind TEXT NOT NULL CHECK (kind IN "
            "('routine', 'safety', 'insurance', 'post_repair', 'other')), "
            "status TEXT NOT NULL DEFAULT 'scheduled' "
            "CHECK (status IN ('scheduled', 'completed', 'cancelled')), "
            "scheduled_on TEXT NOT NULL, inspector TEXT NOT NULL, "
            "result TEXT CHECK (result IN ('pass', 'fail', 'advisory')), "
            "completed_on TEXT, findings TEXT, next_due_on TEXT, "
            "cancel_reason TEXT, " + _META + ", "
            "CHECK ((status = 'completed') = (result IS NOT NULL)), "
            "CHECK ((status = 'completed') = (completed_on IS NOT NULL)), "
            "CHECK (result IS NULL OR result = 'pass' OR findings IS NOT NULL), "
            "CHECK (next_due_on IS NULL OR status = 'completed'), "
            "CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL))",
            index("idx_facility_insp_live", "facility_inspections", "asset_id, kind",
                  unique=True, where="status = 'scheduled'"),
            index("idx_facility_insp_due", "facility_inspections",
                  "status, scheduled_on, asset_id"),
            index("idx_facility_insp_asset", "facility_inspections",
                  "asset_id, completed_on, id"),
        ),
    ),
)
