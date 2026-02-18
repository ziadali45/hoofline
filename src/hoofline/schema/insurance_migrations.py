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
)
