"""Farrier, shoeing & dental migrations 120-124 (G22); docs/farrier.md."""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table, enum_check, fk, index

# Enum tuples feed both the DDL CHECKs and service validation.
SHOE_KINDS = ("barefoot", "front_only", "full_set", "corrective")
CYCLE_STATUSES = ("active", "paused", "ended")
WORK_KINDS = ("trim", "full_set", "half_set", "reset", "lost_shoe", "corrective", "other")
VISIT_STATUSES = ("scheduled", "completed", "cancelled", "no_show")
CHART_STATUSES = ("draft", "finalized", "voided")
FINDING_KINDS = (
    "sharp_points",
    "hooks",
    "waves",
    "ramp",
    "missing",
    "fracture",
    "diastema",
    "other",
)
SEVERITIES = ("mild", "moderate", "severe")
FINDING_ACTIONS = ("floated", "extracted", "monitor", "referral", "none")
FINDING_STATUSES = ("open", "resolved")
COST_KINDS = ("farrier", "dental", "travel", "materials", "other")
COST_METHODS = ("cash", "card", "bank_transfer", "cheque", "other")
COST_STATUSES = ("recorded", "voided")

FARRIER_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        120,
        "shoeing_cycles",
        _table(
            "shoeing_cycles",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + fk("horse_id", "horses")
            + fk("professional_id", "professionals")
            + "shoe_kind TEXT NOT NULL "
            + enum_check("shoe_kind", SHOE_KINDS)
            + ", "
            "status TEXT NOT NULL DEFAULT 'active' " + enum_check("status", CYCLE_STATUSES) + ", "
            "interval_days INTEGER NOT NULL "
            "CHECK (interval_days BETWEEN 7 AND 120), "
            "starts_on TEXT NOT NULL, last_shod_on TEXT, "
            "next_due_on TEXT NOT NULL, "
            "default_cost_cents INTEGER NOT NULL "
            "CHECK (default_cost_cents >= 0), "
            "note TEXT, end_reason TEXT, " + _META + ", "
            "CHECK (next_due_on > starts_on), "
            "CHECK (last_shod_on IS NULL OR (last_shod_on >= starts_on "
            "AND next_due_on > last_shod_on)), "
            "CHECK ((status = 'ended') = (end_reason IS NOT NULL))",
            index(
                "idx_shoeing_cycles_live",
                "shoeing_cycles",
                "horse_id",
                unique=True,
                where="status IN ('active', 'paused')",
            ),
            index("idx_shoeing_cycles_due", "shoeing_cycles", "status, next_due_on"),
            index(
                "idx_shoeing_cycles_pro", "shoeing_cycles", "professional_id, status, next_due_on"
            ),
        ),
    ),
    Migration(
        121,
        "farrier_visits",
        _table(
            "farrier_visits",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "cycle_id INTEGER REFERENCES shoeing_cycles (id), "
            + fk("horse_id", "horses")
            + fk("professional_id", "professionals")
            + "work_kind TEXT NOT NULL "
            + enum_check("work_kind", WORK_KINDS)
            + ", "
            "status TEXT NOT NULL DEFAULT 'scheduled' "
            + enum_check("status", VISIT_STATUSES)
            + ", "
            "scheduled_on TEXT NOT NULL, completed_on TEXT, "
            "cost_cents INTEGER CHECK (cost_cents IS NULL OR cost_cents >= 0), "
            "findings TEXT, cancel_reason TEXT, " + _META + ", "
            "CHECK ((status = 'completed') = "
            "(completed_on IS NOT NULL AND cost_cents IS NOT NULL)), "
            "CHECK ((status IN ('cancelled', 'no_show')) = "
            "(cancel_reason IS NOT NULL))",
            index("idx_farrier_visits_horse", "farrier_visits", "horse_id, status, scheduled_on"),
            index(
                "idx_farrier_visits_pro", "farrier_visits", "professional_id, status, scheduled_on"
            ),
            index("idx_farrier_visits_cycle", "farrier_visits", "cycle_id, status, scheduled_on"),
            index("idx_farrier_visits_due", "farrier_visits", "status, scheduled_on"),
        ),
    ),
    Migration(
        122,
        "dental_charts",
        _table(
            "dental_charts",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + fk("horse_id", "horses")
            + fk("professional_id", "professionals")
            + "status TEXT NOT NULL DEFAULT 'draft' "
            + enum_check("status", CHART_STATUSES)
            + ", "
            "charted_on TEXT NOT NULL, "
            "interval_days INTEGER NOT NULL "
            "CHECK (interval_days BETWEEN 90 AND 730), "
            "next_due_on TEXT, "
            "sedation INTEGER NOT NULL DEFAULT 0 CHECK (sedation IN (0, 1)), "
            "summary TEXT, void_reason TEXT, " + _META + ", "
            "CHECK ((status = 'finalized') = (next_due_on IS NOT NULL)), "
            "CHECK (next_due_on IS NULL OR next_due_on > charted_on), "
            "CHECK ((status = 'voided') = (void_reason IS NOT NULL))",
            index(
                "idx_dental_charts_draft",
                "dental_charts",
                "horse_id",
                unique=True,
                where="status = 'draft'",
            ),
            index("idx_dental_charts_horse", "dental_charts", "horse_id, status, charted_on"),
            index("idx_dental_charts_due", "dental_charts", "status, next_due_on"),
            index("idx_dental_charts_pro", "dental_charts", "professional_id, status, charted_on"),
        ),
    ),
    Migration(
        123,
        "dental_findings",
        _table(
            "dental_findings",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + fk("chart_id", "dental_charts")
            + "tooth TEXT NOT NULL CHECK (length(tooth) = 3), "
            "kind TEXT NOT NULL " + enum_check("kind", FINDING_KINDS) + ", "
            "severity TEXT NOT NULL " + enum_check("severity", SEVERITIES) + ", "
            "action TEXT NOT NULL " + enum_check("action", FINDING_ACTIONS) + ", "
            "status TEXT NOT NULL DEFAULT 'open' " + enum_check("status", FINDING_STATUSES) + ", "
            "resolved_on TEXT, note TEXT, " + _META + ", "
            "CHECK ((status = 'resolved') = (resolved_on IS NOT NULL)), "
            "UNIQUE (chart_id, tooth, kind)",
            index("idx_dental_findings_chart", "dental_findings", "chart_id, status, tooth"),
            index("idx_dental_findings_kind", "dental_findings", "kind, severity, status"),
            index("idx_dental_findings_open", "dental_findings", "status, severity"),
        ),
    ),
    Migration(
        124,
        "care_costs",
        _table(
            "care_costs",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "visit_id INTEGER REFERENCES farrier_visits (id), "
            "chart_id INTEGER REFERENCES dental_charts (id), "
            "kind TEXT NOT NULL " + enum_check("kind", COST_KINDS) + ", "
            "amount_cents INTEGER NOT NULL CHECK (amount_cents > 0), "
            "charged_on TEXT NOT NULL, "
            "method TEXT NOT NULL " + enum_check("method", COST_METHODS) + ", "
            "payee TEXT NOT NULL, external_ref TEXT, "
            "status TEXT NOT NULL DEFAULT 'recorded' " + enum_check("status", COST_STATUSES) + ", "
            "void_reason TEXT, " + _META + ", "
            "CHECK ((visit_id IS NULL) != (chart_id IS NULL)), "
            "CHECK (kind != 'farrier' OR visit_id IS NOT NULL), "
            "CHECK (kind != 'dental' OR chart_id IS NOT NULL), "
            "CHECK ((status = 'voided') = (void_reason IS NOT NULL))",
            index("idx_care_costs_visit", "care_costs", "visit_id, status, charged_on"),
            index("idx_care_costs_chart", "care_costs", "chart_id, status, charged_on"),
            index("idx_care_costs_kind", "care_costs", "kind, status, charged_on"),
            index(
                "idx_care_costs_external",
                "care_costs",
                "external_ref",
                unique=True,
                where="external_ref IS NOT NULL",
            ),
        ),
    ),
)
