"""Insurance claims lifecycle (migration 117).

Submitted to under_review to approved/partially approved/denied/
withdrawn; payouts flip approved claims to paid. See docs.
"""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import insurance_common as ic
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.insurance_migrations import CLAIM_STATUSES, COVERAGE_KINDS
from hoofline.store import Store
from hoofline.validation import optional_text, parse_iso_date, require_actor
from hoofline.validation import require_choice, require_text

_FROM = ("insurance_claims k JOIN insurance_policies p ON p.id = k.policy_id"
         " JOIN insurance_coverage c ON c.id = k.coverage_id"
         " JOIN horses h ON h.id = p.horse_id")
_SELECT = ("SELECT k.*, p.ref AS policy_ref, p.excess_cents AS policy_excess_cents,"
           " c.ref AS coverage_ref, c.kind AS coverage_kind,"
           " c.limit_cents AS coverage_limit_cents,"
           " c.excess_cents AS coverage_excess_cents,"
           " h.ref AS horse_ref, h.name AS horse_name,"
           " (SELECT COALESCE(SUM(y.amount_cents), 0) FROM insurance_payouts y"
           " WHERE y.claim_id = k.id AND y.status = 'recorded') AS paid_cents"
           " FROM " + _FROM)


def effective_excess(row: dict[str, object]) -> int:
    """Coverage excess when set, else the policy excess."""
    return int(str(row["coverage_excess_cents"])) or int(str(row["policy_excess_cents"]))


def claim_view(row: dict[str, object]) -> dict[str, object]:
    approved, paid = row["approved_cents"], int(str(row.get("paid_cents") or 0))
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "policy_ref": str(row["policy_ref"]), "coverage_ref": str(row["coverage_ref"]),
        "coverage_kind": str(row["coverage_kind"]), **fc.label_fields(row, "horse"),
        "incident_on": str(row["incident_on"]), "reported_on": str(row["reported_on"]),
        "description": str(row["description"]),
        "claimed_cents": int(str(row["claimed_cents"])), "status": str(row["status"]),
        "approved_cents": approved, "paid_cents": paid,
        "outstanding_cents": (int(str(approved)) - paid) if approved is not None else None,
        "effective_excess_cents": effective_excess(row),
        "decided_on": row["decided_on"], "decision_note": row["decision_note"],
        **fc.meta(row),
    }


def fetch_claim(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    return ic.fetch_joined(conn, "claim", ref, _SELECT, "k")
