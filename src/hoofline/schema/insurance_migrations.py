"""Horse insurance & claims migrations 115-119 (depth group G21).

Policies (``POL-``) bind one horse and policyholder owner to an
insurer for a dated term; at most one per horse is active. Coverage
(``COV-``) caps each kind, claims (``CLM-``) run to approved/denied/
paid, payouts (``PYO-``) settle them, renewals (``REN-``) carry a
policy to its successor. Money is USD cents. See docs/insurance.md.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table, enum_check, index

# Enum tuples feed both the DDL CHECKs and service validation.
POLICY_STATUSES = ("draft", "active", "lapsed", "expired", "cancelled")
COVERAGE_KINDS = ("mortality", "vet_fees", "theft", "liability", "loss_of_use", "disposal", "other")
COVERAGE_STATUSES, PAYOUT_STATUSES = ("active", "excluded"), ("recorded", "voided")
CLAIM_STATUSES = ("submitted", "under_review", "approved", "partially_approved",
                  "denied", "paid", "withdrawn")
PAYOUT_METHODS = ("bank_transfer", "cheque", "cash", "card", "other")
RENEWAL_STATUSES = ("pending", "offered", "accepted", "declined", "expired", "completed")

INSURANCE_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        115,
        "insurance_policies",
        _table(
            "insurance_policies",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "horse_id INTEGER NOT NULL REFERENCES horses (id), "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "insurer TEXT NOT NULL, policy_number TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft' "
            + enum_check("status", POLICY_STATUSES) + ", "
            "starts_on TEXT NOT NULL, ends_on TEXT NOT NULL, "
            "premium_cents INTEGER NOT NULL CHECK (premium_cents > 0), "
            "sum_insured_cents INTEGER NOT NULL CHECK (sum_insured_cents > 0), "
            "excess_cents INTEGER NOT NULL CHECK (excess_cents >= 0), "
            "status_note TEXT, cancel_reason TEXT, " + _META + ", "
            "CHECK (ends_on > starts_on), "
            "CHECK (excess_cents < sum_insured_cents), "
            "CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL)), "
            "CHECK (status != 'lapsed' OR status_note IS NOT NULL), "
            "UNIQUE (insurer, policy_number)",
            index("idx_insurance_policies_active", "insurance_policies", "horse_id",
                  unique=True, where="status = 'active'"),
            index("idx_insurance_policies_horse", "insurance_policies",
                  "horse_id, status, ends_on"),
            index("idx_insurance_policies_owner", "insurance_policies",
                  "owner_id, status, ends_on"),
            index("idx_insurance_policies_expiry", "insurance_policies",
                  "status, ends_on"),
        ),
    ),
    Migration(
        116,
        "insurance_coverage",
        _table(
            "insurance_coverage",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "policy_id INTEGER NOT NULL REFERENCES insurance_policies (id), "
            "kind TEXT NOT NULL " + enum_check("kind", COVERAGE_KINDS) + ", "
            "status TEXT NOT NULL DEFAULT 'active' "
            + enum_check("status", COVERAGE_STATUSES) + ", "
            "limit_cents INTEGER NOT NULL CHECK (limit_cents > 0), "
            "excess_cents INTEGER NOT NULL CHECK (excess_cents >= 0), "
            "waiting_days INTEGER NOT NULL DEFAULT 0 "
            "CHECK (waiting_days BETWEEN 0 AND 365), "
            "note TEXT, " + _META + ", CHECK (excess_cents <= limit_cents), "
            "UNIQUE (policy_id, kind)",
            index("idx_insurance_coverage_policy", "insurance_coverage",
                  "policy_id, status, kind"),
            index("idx_insurance_coverage_kind", "insurance_coverage", "kind, status"),
        ),
    ),
    Migration(
        117,
        "insurance_claims",
        _table(
            "insurance_claims",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "policy_id INTEGER NOT NULL REFERENCES insurance_policies (id), "
            "coverage_id INTEGER NOT NULL REFERENCES insurance_coverage (id), "
            "incident_on TEXT NOT NULL, reported_on TEXT NOT NULL, "
            "description TEXT NOT NULL, "
            "claimed_cents INTEGER NOT NULL CHECK (claimed_cents > 0), "
            "status TEXT NOT NULL DEFAULT 'submitted' "
            + enum_check("status", CLAIM_STATUSES) + ", "
            "approved_cents INTEGER CHECK (approved_cents IS NULL OR approved_cents > 0), "
            "decided_on TEXT, decision_note TEXT, " + _META + ", "
            "CHECK (reported_on >= incident_on), "
            "CHECK (approved_cents IS NULL OR approved_cents <= claimed_cents), "
            "CHECK (status NOT IN ('approved', 'partially_approved', 'paid') "
            "OR (approved_cents IS NOT NULL AND decided_on IS NOT NULL)), "
            "CHECK (status != 'partially_approved' OR approved_cents < claimed_cents), "
            "CHECK (status != 'approved' OR approved_cents = claimed_cents), "
            "CHECK (status NOT IN ('denied', 'withdrawn') OR approved_cents IS NULL)",
            index("idx_insurance_claims_policy", "insurance_claims",
                  "policy_id, status, reported_on"),
            index("idx_insurance_claims_coverage", "insurance_claims",
                  "coverage_id, status"),
            index("idx_insurance_claims_status", "insurance_claims", "status, reported_on"),
        ),
    ),
)
