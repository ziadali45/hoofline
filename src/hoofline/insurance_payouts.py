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
from hoofline.validation import optional_text as optional_text
from hoofline.validation import parse_iso_date as parse_iso_date
from hoofline.validation import require_actor as require_actor
from hoofline.validation import require_choice as require_choice
from hoofline.validation import require_text as require_text

_FROM = (
    "insurance_payouts y JOIN insurance_claims k ON k.id = y.claim_id"
    " JOIN insurance_policies p ON p.id = k.policy_id"
)
_SELECT = (
    "SELECT y.*, k.ref AS claim_ref, k.status AS claim_status, p.ref AS policy_ref FROM " + _FROM
)


def payout_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "claim_ref": str(row["claim_ref"]),
        "claim_status": str(row["claim_status"]),
        "policy_ref": str(row["policy_ref"]),
        "amount_cents": int(str(row["amount_cents"])),
        "paid_on": str(row["paid_on"]),
        "method": str(row["method"]),
        "payee": str(row["payee"]),
        "external_ref": row["external_ref"],
        "status": str(row["status"]),
        "void_reason": row["void_reason"],
        **fc.meta(row),
    }


def fetch_payout(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    return ic.fetch_joined(conn, "payout", ref, _SELECT, "y")


def _paid_total(conn: sqlite3.Connection, claim_id: object) -> int:
    return ic.sum_cents(
        conn,
        "SELECT COALESCE(SUM(amount_cents), 0)"
        " FROM insurance_payouts WHERE claim_id = ?"
        " AND status = 'recorded'",
        (claim_id,),
    )


def record_payout(
    store: Store,
    *,
    actor: str,
    claim_ref: str,
    amount_cents: int,
    paid_on: str,
    method: str,
    payee: str,
    external_ref: str | None = None,
) -> dict[str, object]:
    """Record a settlement line against an approved claim.

    Partial settlements accumulate; the line that reaches the
    approved amount flips the claim to ``paid`` in the same
    transaction. Overpayment is a conflict, never clamped.
    """
    who = require_actor(actor)
    amount = ic.positive_cents(amount_cents, "amount_cents")
    paid = parse_iso_date(paid_on, "paid_on")
    clean_method = require_choice(method, "method", PAYOUT_METHODS)
    clean_payee = require_text(payee, "payee", max_length=120)
    clean_external = optional_text(external_ref, "external_ref", max_length=60)
    stamp, ref = fc.utc_now_iso(), fc.new_reference("PYO")
    with store.transaction() as conn:
        claim = claims.fetch_claim(conn, claim_ref)
        if claim["status"] not in ("approved", "partially_approved"):
            raise ConflictError(f"{claim['status']} claim takes no payouts", detail=claim_ref)
        if paid < str(claim["decided_on"]):
            raise ValidationError("paid_on must not precede decided_on", detail=paid)
        approved = int(str(claim["approved_cents"]))
        already = _paid_total(conn, claim["id"])
        if already + amount > approved:
            raise ConflictError(
                "payout exceeds approved amount still outstanding", detail=str(approved - already)
            )
        ic.create(
            conn,
            "insurance_payouts",
            {
                "ref": ref,
                "claim_id": claim["id"],
                "amount_cents": amount,
                "paid_on": paid,
                "method": clean_method,
                "payee": clean_payee,
                "external_ref": clean_external,
                "status": "recorded",
            },
            who,
            stamp,
            "insurance.payout.record",
            ref,
            {"claim_ref": claim_ref, "amount_cents": amount, "method": clean_method},
        )
        if already + amount == approved:
            ic.move(
                conn,
                "claim",
                claim,
                "paid",
                {},
                who,
                stamp,
                "insurance.claim.paid",
                {"paid_cents": approved},
            )
        return payout_view(fetch_payout(conn, ref))


def get_payout(store: Store, ref: str) -> dict[str, object]:
    return ic.get_joined(store, "payout", ref, _SELECT, "y", payout_view)


_SORTS = {
    "ref": "y.ref",
    "paid_on": "y.paid_on",
    "amount_cents": "y.amount_cents",
    "status": "y.status",
    "method": "y.method",
}


def list_payouts(
    store: Store,
    *,
    page: fc.Page,
    sort: str = "paid_on",
    status: str | None = None,
    method: str | None = None,
    claim_ref: str | None = None,
    policy_ref: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Paged payouts; paid window inclusive both ends."""
    return fc.listing(
        store,
        alias="y",
        from_where=_FROM,
        select=_SELECT,
        view=payout_view,
        page=page,
        sort=sort,
        sorts=_SORTS,
        choices=(("y.status", status, PAYOUT_STATUSES), ("y.method", method, PAYOUT_METHODS)),
        refs=(("k.ref", claim_ref, "claim ref"), ("p.ref", policy_ref, "policy ref")),
        window=("y.paid_on", from_on, to_on),
    )


def void_payout(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Void a recorded payout; a paid claim reopens to approved/partial."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    clean = ic.required_note(reason, "voided payout")
    with store.transaction() as conn:
        row = fetch_payout(conn, ref)
        if row["status"] != "recorded":
            raise ConflictError(f"payout is {row['status']}", detail=ref)
        fc.audited_update(
            conn,
            "insurance_payouts",
            row["id"],
            {"status": "voided", "void_reason": clean},
            who,
            stamp,
            ic.audit,
            "insurance.payout.void",
            ref,
            {"reason": clean, "amount_cents": row["amount_cents"]},
        )
        if row["claim_status"] == "paid":
            claim = claims.fetch_claim(conn, str(row["claim_ref"]))
            target = (
                "approved"
                if claim["approved_cents"] == claim["claimed_cents"]
                else "partially_approved"
            )
            fc.update_row(
                conn, "insurance_claims", claim["id"], {"status": target}, stamp=stamp, actor=who
            )
            ic.audit(
                conn,
                who,
                "insurance.claim.reopen",
                str(claim["ref"]),
                {"from": "paid", "to": target},
                stamp,
            )
        return payout_view(fetch_payout(conn, ref))
