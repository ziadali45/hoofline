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

from hoofline.schema.base import _META, Migration, _table, enum_check, index

# Enum tuples are the single source for the DDL CHECKs below and
# for facility_common's service-layer validation.
ASSET_KINDS = ("building", "fencing", "plumbing", "electrical", "machinery", "surface", "other")
ASSET_CONDITIONS, ASSET_STATUSES = (
    ("good", "fair", "poor", "unsafe"),
    ("active", "maintenance", "out_of_service", "retired"),
)
TRADES = (
    "general",
    "building",
    "fencing",
    "plumbing",
    "electrical",
    "machinery",
    "surface",
    "other",
)
CONTRACTOR_STATUSES, PRIORITIES = (
    ("active", "suspended", "archived"),
    ("low", "normal", "high", "urgent"),
)
WORK_STATUSES = ("open", "scheduled", "in_progress", "on_hold", "completed", "cancelled")
INSPECTION_KINDS = ("routine", "safety", "insurance", "post_repair", "other")
INSPECTION_STATUSES, INSPECTION_RESULTS = (
    ("scheduled", "completed", "cancelled"),
    ("pass", "fail", "advisory"),
)
COST_KINDS, COST_STATUSES = (
    ("labour", "materials", "hire", "permit", "other"),
    ("recorded", "voided"),
)

FACILITY_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        105,
        "facility_assets",
        _table(
            "facility_assets",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL " + enum_check("kind", ASSET_KINDS) + ", "
            "name TEXT NOT NULL, location TEXT NOT NULL, "
            "condition TEXT NOT NULL DEFAULT 'good' "
            + enum_check("condition", ASSET_CONDITIONS)
            + ", "
            "status TEXT NOT NULL DEFAULT 'active' " + enum_check("status", ASSET_STATUSES) + ", "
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
            "trade TEXT NOT NULL " + enum_check("trade", TRADES) + ", "
            "email TEXT, phone TEXT, "
            "status TEXT NOT NULL DEFAULT 'active' "
            + enum_check("status", CONTRACTOR_STATUSES)
            + ", "
            "hourly_cents INTEGER NOT NULL CHECK (hourly_cents >= 0), "
            "insurance_expires_on TEXT, license_no TEXT, " + _META,
            index(
                "idx_facility_contractors_email",
                "facility_contractors",
                "email",
                unique=True,
                where="email IS NOT NULL",
            ),
            index("idx_facility_contractors_status", "facility_contractors", "status, trade, name"),
            index(
                "idx_facility_contractors_insurance",
                "facility_contractors",
                "insurance_expires_on, status",
            ),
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
            "priority TEXT NOT NULL DEFAULT 'normal' " + enum_check("priority", PRIORITIES) + ", "
            "status TEXT NOT NULL DEFAULT 'open' " + enum_check("status", WORK_STATUSES) + ", "
            "scheduled_on TEXT, due_on TEXT NOT NULL, "
            "started_at TEXT, completed_at TEXT, "
            "completion_note TEXT, cancel_reason TEXT, "
            "estimated_cents INTEGER NOT NULL CHECK (estimated_cents >= 0), " + _META + ", "
            "CHECK (scheduled_on IS NULL OR due_on >= scheduled_on), "
            "CHECK (status != 'scheduled' OR "
            "(scheduled_on IS NOT NULL AND contractor_id IS NOT NULL)), "
            "CHECK (status NOT IN ('in_progress', 'on_hold', 'completed') "
            "OR started_at IS NOT NULL), "
            "CHECK ((status = 'completed') = (completed_at IS NOT NULL)), "
            "CHECK (status != 'completed' OR completion_note IS NOT NULL), "
            "CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL))",
            index("idx_facility_work_asset", "facility_work_orders", "asset_id, status, due_on"),
            index(
                "idx_facility_work_contractor",
                "facility_work_orders",
                "contractor_id, status, scheduled_on",
            ),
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
            "kind TEXT NOT NULL " + enum_check("kind", INSPECTION_KINDS) + ", "
            "status TEXT NOT NULL DEFAULT 'scheduled' "
            + enum_check("status", INSPECTION_STATUSES)
            + ", "
            "scheduled_on TEXT NOT NULL, inspector TEXT NOT NULL, "
            "result TEXT " + enum_check("result", INSPECTION_RESULTS) + ", "
            "completed_on TEXT, findings TEXT, next_due_on TEXT, "
            "cancel_reason TEXT, " + _META + ", "
            "CHECK ((status = 'completed') = (result IS NOT NULL)), "
            "CHECK ((status = 'completed') = (completed_on IS NOT NULL)), "
            "CHECK (result IS NULL OR result = 'pass' OR findings IS NOT NULL), "
            "CHECK (next_due_on IS NULL OR status = 'completed'), "
            "CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL))",
            index(
                "idx_facility_insp_live",
                "facility_inspections",
                "asset_id, kind",
                unique=True,
                where="status = 'scheduled'",
            ),
            index(
                "idx_facility_insp_due", "facility_inspections", "status, scheduled_on, asset_id"
            ),
            index("idx_facility_insp_asset", "facility_inspections", "asset_id, completed_on, id"),
        ),
    ),
    Migration(
        109,
        "facility_costs",
        _table(
            "facility_costs",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "asset_id INTEGER NOT NULL REFERENCES facility_assets (id), "
            "work_order_id INTEGER REFERENCES facility_work_orders (id), "
            "contractor_id INTEGER REFERENCES facility_contractors (id), "
            "kind TEXT NOT NULL " + enum_check("kind", COST_KINDS) + ", "
            "status TEXT NOT NULL DEFAULT 'recorded' " + enum_check("status", COST_STATUSES) + ", "
            "amount_cents INTEGER NOT NULL CHECK (amount_cents > 0), "
            "incurred_on TEXT NOT NULL, description TEXT NOT NULL, "
            "invoice_ref TEXT, void_reason TEXT, " + _META + ", "
            "CHECK ((status = 'voided') = (void_reason IS NOT NULL))",
            index("idx_facility_costs_asset", "facility_costs", "asset_id, status, incurred_on"),
            index(
                "idx_facility_costs_work", "facility_costs", "work_order_id, status, incurred_on"
            ),
            index(
                "idx_facility_costs_contractor",
                "facility_costs",
                "contractor_id, status, incurred_on",
            ),
            index("idx_facility_costs_kind", "facility_costs", "kind, status, incurred_on"),
        ),
    ),
)
