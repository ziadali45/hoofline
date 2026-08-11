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
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_text,
)

_FROM = (
    "insurance_claims k JOIN insurance_policies p ON p.id = k.policy_id"
    " JOIN insurance_coverage c ON c.id = k.coverage_id"
    " JOIN horses h ON h.id = p.horse_id"
)
_SELECT = (
    "SELECT k.*, p.ref AS policy_ref, p.excess_cents AS policy_excess_cents,"
    " c.ref AS coverage_ref, c.kind AS coverage_kind,"
    " c.limit_cents AS coverage_limit_cents,"
    " c.excess_cents AS coverage_excess_cents,"
    " h.ref AS horse_ref, h.name AS horse_name,"
    " (SELECT COALESCE(SUM(y.amount_cents), 0) FROM insurance_payouts y"
    " WHERE y.claim_id = k.id AND y.status = 'recorded') AS paid_cents"
    " FROM " + _FROM
)
CLAIM_SELECT = _SELECT


def effective_excess(row: dict[str, object]) -> int:
    """Coverage excess when set, else the policy excess."""
    return int(str(row["coverage_excess_cents"])) or int(str(row["policy_excess_cents"]))


def claim_view(row: dict[str, object]) -> dict[str, object]:
    approved, paid = row["approved_cents"], int(str(row.get("paid_cents") or 0))
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "policy_ref": str(row["policy_ref"]),
        "coverage_ref": str(row["coverage_ref"]),
        "coverage_kind": str(row["coverage_kind"]),
        **fc.label_fields(row, "horse"),
        "incident_on": str(row["incident_on"]),
        "reported_on": str(row["reported_on"]),
        "description": str(row["description"]),
        "claimed_cents": int(str(row["claimed_cents"])),
        "status": str(row["status"]),
        "approved_cents": approved,
        "paid_cents": paid,
        "outstanding_cents": (int(str(approved)) - paid) if approved is not None else None,
        "effective_excess_cents": effective_excess(row),
        "decided_on": row["decided_on"],
        "decision_note": row["decision_note"],
        **fc.meta(row),
    }


def fetch_claim(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    return ic.fetch_joined(conn, "claim", ref, _SELECT, "k")


def file_claim(
    store: Store,
    *,
    actor: str,
    coverage_ref: str,
    incident_on: str,
    reported_on: str,
    description: str,
    claimed_cents: int,
) -> dict[str, object]:
    """File a submitted claim against one active coverage line.

    Incident inside term and after waiting period; reporting may
    lag term end by ``REPORT_GRACE_DAYS``; duplicates conflict.
    """
    who = require_actor(actor)
    incident = parse_iso_date(incident_on, "incident_on")
    reported = parse_iso_date(reported_on, "reported_on")
    if reported < incident:
        raise ValidationError("reported_on must not precede incident_on", detail=reported)
    clean_description = require_text(description, "description", max_length=500)
    claimed = ic.positive_cents(claimed_cents, "claimed_cents")
    stamp, ref = fc.utc_now_iso(), fc.new_reference("CLM")
    with store.transaction() as conn:
        coverage = ic.fetch_ref(conn, "coverage", coverage_ref)
        policy = dict(
            conn.execute(
                "SELECT * FROM insurance_policies WHERE id = ?", (coverage["policy_id"],)
            ).fetchone()
        )
        if policy["status"] in ("draft", "cancelled"):
            raise ConflictError(
                f"{policy['status']} policy takes no claims", detail=str(policy["ref"])
            )
        if coverage["status"] != "active":
            raise ConflictError("excluded coverage takes no claims", detail=coverage_ref)
        cover_from = fc.add_days(str(policy["starts_on"]), int(str(coverage["waiting_days"])))
        if not cover_from <= incident <= str(policy["ends_on"]):
            raise ConflictError("incident outside covered term or waiting period", detail=incident)
        if reported > fc.add_days(str(policy["ends_on"]), ic.REPORT_GRACE_DAYS):
            raise ConflictError("reported after the reporting grace period", detail=reported)
        duplicate = ic.exists(
            conn,
            "SELECT COUNT(*) FROM insurance_claims"
            " WHERE coverage_id = ? AND incident_on = ?"
            " AND claimed_cents = ? AND status IN " + ic.OPEN_CLAIMS_SQL,
            (coverage["id"], incident, claimed),
        )
        if duplicate:
            raise ConflictError("identical open claim already filed", detail=coverage_ref)
        ic.create(
            conn,
            "insurance_claims",
            {
                "ref": ref,
                "policy_id": policy["id"],
                "coverage_id": coverage["id"],
                "incident_on": incident,
                "reported_on": reported,
                "description": clean_description,
                "claimed_cents": claimed,
                "status": "submitted",
            },
            who,
            stamp,
            "insurance.claim.file",
            ref,
            {
                "coverage_ref": coverage_ref,
                "policy_ref": policy["ref"],
                "claimed_cents": claimed,
                "incident_on": incident,
            },
        )
        return claim_view(fetch_claim(conn, ref))


def get_claim(store: Store, ref: str) -> dict[str, object]:
    return ic.get_joined(store, "claim", ref, _SELECT, "k", claim_view)


_SORTS = {
    "ref": "k.ref",
    "status": "k.status",
    "incident_on": "k.incident_on",
    "reported_on": "k.reported_on",
    "claimed_cents": "k.claimed_cents",
}


def list_claims(
    store: Store,
    *,
    page: fc.Page,
    sort: str = "reported_on",
    status: str | None = None,
    kind: str | None = None,
    policy_ref: str | None = None,
    coverage_ref: str | None = None,
    horse_ref: str | None = None,
) -> dict[str, object]:
    """Paged claims; exact filters, allow-list sort, bound params."""
    return fc.listing(
        store,
        alias="k",
        from_where=_FROM,
        select=_SELECT,
        view=claim_view,
        page=page,
        sort=sort,
        sorts=_SORTS,
        choices=(("k.status", status, CLAIM_STATUSES), ("c.kind", kind, COVERAGE_KINDS)),
        refs=(
            ("p.ref", policy_ref, "policy ref"),
            ("c.ref", coverage_ref, "coverage ref"),
            ("h.ref", horse_ref, "horse ref"),
        ),
    )


def review_claim(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    """Submitted to under_review; decisions only happen from review."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    with store.transaction() as conn:
        row = fetch_claim(conn, ref)
        ic.move(conn, "claim", row, "under_review", {}, who, stamp, "insurance.claim.review", {})
        return claim_view(fetch_claim(conn, ref))


def decide_claim(
    store: Store,
    *,
    actor: str,
    ref: str,
    approved_cents: int,
    decided_on: str,
    note: str | None = None,
) -> dict[str, object]:
    """Approve in full or part from under_review.

    Approval is capped by claimed minus effective excess and by
    the coverage limit other approved claims have not used; a
    claim at or below its excess can only be denied.
    """
    who, stamp = require_actor(actor), fc.utc_now_iso()
    approved = ic.positive_cents(approved_cents, "approved_cents")
    decided = parse_iso_date(decided_on, "decided_on")
    clean_note = optional_text(note, "note", max_length=500)
    with store.transaction() as conn:
        row = fetch_claim(conn, ref)
        if decided < str(row["reported_on"]):
            raise ValidationError("decided_on must not precede reported_on", detail=decided)
        claimed, excess = int(str(row["claimed_cents"])), effective_excess(row)
        if approved > claimed - excess:
            raise ConflictError("approved exceeds claimed minus excess", detail=str(approved))
        used = ic.sum_cents(
            conn,
            "SELECT COALESCE(SUM(approved_cents), 0)"
            " FROM insurance_claims WHERE coverage_id = ?"
            " AND id != ? AND status IN " + ic.APPROVED_CLAIMS_SQL,
            (row["coverage_id"], row["id"]),
        )
        remaining = int(str(row["coverage_limit_cents"])) - used
        if approved > remaining:
            raise ConflictError("approved exceeds remaining coverage limit", detail=str(remaining))
        target = "approved" if approved == claimed else "partially_approved"
        ic.move(
            conn,
            "claim",
            row,
            target,
            {"approved_cents": approved, "decided_on": decided, "decision_note": clean_note},
            who,
            stamp,
            "insurance.claim.decide",
            {"approved_cents": approved, "decided_on": decided},
        )
        return claim_view(fetch_claim(conn, ref))


def _close_claim(
    store: Store, actor: str, ref: str, target: str, note: str, on: str, action: str
) -> dict[str, object]:
    """Deny/withdraw: terminal, reason and decision day recorded."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    clean = ic.required_note(note, f"{target} claim")
    decided = parse_iso_date(on, "decided_on")
    with store.transaction() as conn:
        row = fetch_claim(conn, ref)
        if decided < str(row["reported_on"]):
            raise ValidationError("decided_on must not precede reported_on", detail=decided)
        ic.move(
            conn,
            "claim",
            row,
            target,
            {"approved_cents": None, "decided_on": decided, "decision_note": clean},
            who,
            stamp,
            action,
            {"decided_on": decided, "note": clean},
        )
        return claim_view(fetch_claim(conn, ref))


def deny_claim(store: Store, *, actor: str, ref: str, note: str,
               decided_on: str) -> dict[str, object]:
    """Under review to denied, with the reason on record."""
    return _close_claim(store, actor, ref, "denied", note, decided_on,
                        "insurance.claim.deny")


def withdraw_claim(store: Store, *, actor: str, ref: str, reason: str,
                   decided_on: str) -> dict[str, object]:
    """Submitted/under review to withdrawn, with the reason recorded."""
    return _close_claim(store, actor, ref, "withdrawn", reason, decided_on,
                        "insurance.claim.withdraw")
