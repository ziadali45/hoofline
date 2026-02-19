"""Claim payouts: recorded/voided settlement lines (migration 118).

Recorded payouts never exceed the approved amount; reaching it
flips the claim to ``paid``, and voiding the line that completed
it reopens the claim. See ``docs/insurance.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import insurance_claims as claims
from hoofline import insurance_common as ic
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.insurance_migrations import PAYOUT_METHODS, PAYOUT_STATUSES
from hoofline.store import Store
from hoofline.validation import optional_text, parse_iso_date, require_actor
from hoofline.validation import require_choice, require_text

_FROM = ("insurance_payouts y JOIN insurance_claims k ON k.id = y.claim_id"
         " JOIN insurance_policies p ON p.id = k.policy_id")
_SELECT = ("SELECT y.*, k.ref AS claim_ref, k.status AS claim_status,"
           " p.ref AS policy_ref FROM " + _FROM)


def payout_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "claim_ref": str(row["claim_ref"]), "claim_status": str(row["claim_status"]),
        "policy_ref": str(row["policy_ref"]),
        "amount_cents": int(str(row["amount_cents"])), "paid_on": str(row["paid_on"]),
        "method": str(row["method"]), "payee": str(row["payee"]),
        "external_ref": row["external_ref"], "status": str(row["status"]),
        "void_reason": row["void_reason"], **fc.meta(row),
    }


def fetch_payout(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    return ic.fetch_joined(conn, "payout", ref, _SELECT, "y")


def _paid_total(conn: sqlite3.Connection, claim_id: object) -> int:
    row = conn.execute("SELECT COALESCE(SUM(amount_cents), 0) FROM insurance_payouts"
                       " WHERE claim_id = ? AND status = 'recorded'",
                       (claim_id,)).fetchone()
    return int(row[0])
