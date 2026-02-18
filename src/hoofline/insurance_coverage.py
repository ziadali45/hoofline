"""Policy coverage lines: caps per insured kind (migration 116).

One line per kind per policy, each with a limit, an excess, and
a waiting period. ``used_cents`` sums approved claim amounts on
the line; ``remaining_cents`` is what new approvals may still
take. See ``docs/insurance.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import insurance_common as ic
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.insurance_migrations import COVERAGE_KINDS, COVERAGE_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
)

_FROM = ("insurance_coverage c JOIN insurance_policies p ON p.id = c.policy_id"
         " JOIN horses h ON h.id = p.horse_id")
_SELECT = ("SELECT c.*, p.ref AS policy_ref, p.status AS policy_status,"
           " h.ref AS horse_ref, h.name AS horse_name,"
           " (SELECT COALESCE(SUM(k.approved_cents), 0) FROM insurance_claims k"
           " WHERE k.coverage_id = c.id AND k.status IN"
           " ('approved', 'partially_approved', 'paid')) AS used_cents FROM " + _FROM)


def coverage_view(row: dict[str, object]) -> dict[str, object]:
    limit, used = int(str(row["limit_cents"])), int(str(row.get("used_cents") or 0))
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        "policy_ref": str(row["policy_ref"]), "policy_status": str(row["policy_status"]),
        **fc.label_fields(row, "horse"), "kind": str(row["kind"]),
        "status": str(row["status"]), "limit_cents": limit,
        "excess_cents": int(str(row["excess_cents"])),
        "waiting_days": int(str(row["waiting_days"])), "note": row["note"],
        "used_cents": used, "remaining_cents": limit - used, **fc.meta(row),
    }


def fetch_coverage(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined coverage row by ref; NotFoundError when absent."""
    return ic.fetch_joined(conn, "coverage", ref, _SELECT, "c")


def _check_terms(limit: int, excess: int) -> None:
    if excess > limit:
        raise ValidationError("excess_cents must not exceed limit_cents", detail=str(excess))


def add_coverage(store: Store, *, actor: str, policy_ref: str, kind: str,
                 limit_cents: int, excess_cents: int, waiting_days: int = 0,
                 note: str | None = None) -> dict[str, object]:
    """Add one coverage kind to a draft or active policy."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", COVERAGE_KINDS)
    limit = ic.positive_cents(limit_cents, "limit_cents")
    excess = require_money_cents(excess_cents, "excess_cents")
    _check_terms(limit, excess)
    waiting = require_int(waiting_days, "waiting_days", minimum=0, maximum=365)
    clean_note = optional_text(note, "note", max_length=500)
    stamp, ref = fc.utc_now_iso(), fc.new_reference("COV")
    with store.transaction() as conn:
        policy = ic.fetch_ref(conn, "policy", policy_ref)
        if policy["status"] not in ("draft", "active"):
            raise ConflictError(f"{policy['status']} policy takes no new coverage",
                                detail=policy_ref)
        clash = ic.count(conn, "SELECT COUNT(*) FROM insurance_coverage"
                               " WHERE policy_id = ? AND kind = ?",
                         (policy["id"], clean_kind))
        if clash:
            raise ConflictError("policy already covers this kind", detail=clean_kind)
        ic.insert(conn, "insurance_coverage",
                  {"ref": ref, "policy_id": policy["id"], "kind": clean_kind,
                   "status": "active", "limit_cents": limit, "excess_cents": excess,
                   "waiting_days": waiting, "note": clean_note}, who, stamp)
        ic.audit(conn, who, "insurance.coverage.add", ref,
                 {"policy_ref": policy_ref, "kind": clean_kind, "limit_cents": limit,
                  "excess_cents": excess, "waiting_days": waiting}, stamp)
        return coverage_view(fetch_coverage(conn, ref))


def get_coverage(store: Store, ref: str) -> dict[str, object]:
    return ic.get_joined(store, "coverage", ref, _SELECT, "c", coverage_view)
