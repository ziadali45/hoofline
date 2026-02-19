"""Policy renewals (migration 119); see ``docs/insurance.md``."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import insurance_common as ic
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.insurance_migrations import RENEWAL_STATUSES
from hoofline.store import Store
from hoofline.validation import optional_text, parse_iso_date, require_actor
from hoofline.validation import require_text

_FROM = ("insurance_renewals r JOIN insurance_policies p ON p.id = r.policy_id"
         " JOIN horses h ON h.id = p.horse_id LEFT JOIN insurance_policies s"
         " ON s.id = r.successor_policy_id")
_SELECT = ("SELECT r.*, p.ref AS policy_ref, p.ends_on AS policy_ends_on,"
           " p.premium_cents AS policy_premium_cents, h.ref AS horse_ref,"
           " h.name AS horse_name, s.ref AS successor_ref FROM " + _FROM)


def renewal_view(row: dict[str, object]) -> dict[str, object]:
    return {"id": int(str(row["id"])), "ref": str(row["ref"]), "policy_ref": str(row["policy_ref"]),
            "successor_ref": row.get("successor_ref"), **fc.label_fields(row, "horse"),
            "due_on": str(row["due_on"]), "status": str(row["status"]),
            "offered_premium_cents": row["offered_premium_cents"],
            "current_premium_cents": int(str(row["policy_premium_cents"])),
            "offered_on": row["offered_on"], "decided_on": row["decided_on"], "note": row["note"],
            **fc.meta(row)}


def fetch_renewal(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    return ic.fetch_joined(conn, "renewal", ref, _SELECT, "r")


def schedule_renewal(store: Store, *, actor: str, policy_ref: str,
                     due_on: str | None = None) -> dict[str, object]:
    """Open a pending renewal; due defaults to the policy end."""
    who, stamp, ref = require_actor(actor), fc.utc_now_iso(), fc.new_reference("REN")
    due = parse_iso_date(due_on, "due_on") if due_on is not None else None
    with store.transaction() as conn:
        policy = ic.fetch_ref(conn, "policy", policy_ref)
        if policy["status"] not in ("active", "lapsed"):
            raise ConflictError(f"{policy['status']} policy takes no renewal", detail=policy_ref)
        live = ic.count(conn, "SELECT COUNT(*) FROM insurance_renewals WHERE policy_id = ?"
                              " AND status IN ('pending', 'offered')", (policy["id"],))
        if live:
            raise ConflictError("policy already has a live renewal", detail=policy_ref)
        ic.insert(conn, "insurance_renewals", {"ref": ref, "policy_id": policy["id"],
                  "status": "pending", "due_on": due or str(policy["ends_on"])}, who, stamp)
        ic.audit(conn, who, "insurance.renewal.schedule", ref,
                 {"policy_ref": policy_ref, "due_on": due or policy["ends_on"]}, stamp)
        return renewal_view(fetch_renewal(conn, ref))
