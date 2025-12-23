"""Insurance policies: create, show, list, and lifecycle moves.

A policy starts ``draft``; activation needs active coverage and
no other active policy for the horse. ``lapsed`` keeps the term
for reinstatement, ``expired`` and ``cancelled`` are terminal,
and nothing is hard-deleted. See ``docs/insurance.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import insurance_common as ic
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.insurance_migrations import POLICY_STATUSES
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_money_cents
from hoofline.validation import require_text

_FROM = ("insurance_policies p JOIN horses h ON h.id = p.horse_id"
         " JOIN owners o ON o.id = p.owner_id")
_SELECT = ("SELECT p.*, h.ref AS horse_ref, h.name AS horse_name,"
           " o.ref AS owner_ref, o.display_name AS owner_name,"
           " (SELECT COUNT(*) FROM insurance_coverage c WHERE c.policy_id = p.id"
           " AND c.status = 'active') AS active_coverage_count,"
           " (SELECT COUNT(*) FROM insurance_claims k WHERE k.policy_id = p.id"
           " AND k.status IN ('submitted', 'under_review', 'approved',"
           " 'partially_approved')) AS open_claim_count FROM " + _FROM)


def policy_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        **fc.label_fields(row, "horse"), **fc.label_fields(row, "owner"),
        "insurer": str(row["insurer"]), "policy_number": str(row["policy_number"]),
        "status": str(row["status"]), "starts_on": str(row["starts_on"]),
        "ends_on": str(row["ends_on"]), "premium_cents": int(str(row["premium_cents"])),
        "sum_insured_cents": int(str(row["sum_insured_cents"])),
        "excess_cents": int(str(row["excess_cents"])),
        "status_note": row["status_note"], "cancel_reason": row["cancel_reason"],
        "active_coverage_count": int(str(row.get("active_coverage_count") or 0)),
        "open_claim_count": int(str(row.get("open_claim_count") or 0)), **fc.meta(row),
    }


def fetch_policy(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined policy row by ref; NotFoundError when absent."""
    return fc.fetch_joined(conn, "policy", ref, _SELECT, "p")
