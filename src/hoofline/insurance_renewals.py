"""Policy renewals (migration 119); see ``docs/insurance.md``."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import insurance_common as ic
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.insurance_migrations import RENEWAL_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_text,
)

_FROM = (
    "insurance_renewals r JOIN insurance_policies p ON p.id = r.policy_id"
    " JOIN horses h ON h.id = p.horse_id LEFT JOIN insurance_policies s"
    " ON s.id = r.successor_policy_id"
)
_SELECT = (
    "SELECT r.*, p.ref AS policy_ref, p.ends_on AS policy_ends_on,"
    " p.premium_cents AS policy_premium_cents, h.ref AS horse_ref,"
    " h.name AS horse_name, s.ref AS successor_ref FROM " + _FROM
)


def renewal_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "policy_ref": str(row["policy_ref"]),
        "successor_ref": row.get("successor_ref"),
        **fc.label_fields(row, "horse"),
        "due_on": str(row["due_on"]),
        "status": str(row["status"]),
        "offered_premium_cents": row["offered_premium_cents"],
        "current_premium_cents": int(str(row["policy_premium_cents"])),
        "offered_on": row["offered_on"],
        "decided_on": row["decided_on"],
        "note": row["note"],
        **fc.meta(row),
    }


def fetch_renewal(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    return ic.fetch_joined(conn, "renewal", ref, _SELECT, "r")


def schedule_renewal(
    store: Store, *, actor: str, policy_ref: str, due_on: str | None = None
) -> dict[str, object]:
    """Open a pending renewal; due defaults to the policy end."""
    who, stamp, ref = require_actor(actor), fc.utc_now_iso(), fc.new_reference("REN")
    due = parse_iso_date(due_on, "due_on") if due_on is not None else None
    with store.transaction() as conn:
        policy = ic.fetch_ref(conn, "policy", policy_ref)
        if policy["status"] not in ("active", "lapsed"):
            raise ConflictError(f"{policy['status']} policy takes no renewal", detail=policy_ref)
        live = ic.exists(
            conn,
            "SELECT COUNT(*) FROM insurance_renewals WHERE policy_id = ?"
            " AND status IN ('pending', 'offered')",
            (policy["id"],),
        )
        if live:
            raise ConflictError("policy already has a live renewal", detail=policy_ref)
        ic.create(
            conn,
            "insurance_renewals",
            {
                "ref": ref,
                "policy_id": policy["id"],
                "status": "pending",
                "due_on": due or str(policy["ends_on"]),
            },
            who,
            stamp,
            "insurance.renewal.schedule",
            ref,
            {"policy_ref": policy_ref, "due_on": due or policy["ends_on"]},
        )
        return renewal_view(fetch_renewal(conn, ref))


def offer_renewal(
    store: Store,
    *,
    actor: str,
    ref: str,
    premium_cents: int,
    offered_on: str,
    note: str | None = None,
) -> dict[str, object]:
    """Pending to offered at a quoted premium for the successor term."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    premium = ic.positive_cents(premium_cents, "premium_cents")
    offered = parse_iso_date(offered_on, "offered_on")
    clean_note = optional_text(note, "note", max_length=500)
    with store.transaction() as conn:
        row = fetch_renewal(conn, ref)
        ic.move(
            conn,
            "renewal",
            row,
            "offered",
            {"offered_premium_cents": premium, "offered_on": offered, "note": clean_note},
            who,
            stamp,
            "insurance.renewal.offer",
            {"premium_cents": premium, "offered_on": offered},
        )
        return renewal_view(fetch_renewal(conn, ref))


def get_renewal(store: Store, ref: str) -> dict[str, object]:
    return ic.get_joined(store, "renewal", ref, _SELECT, "r", renewal_view)


_SORTS = {"ref": "r.ref", "due_on": "r.due_on", "status": "r.status"}


def list_renewals(
    store: Store,
    *,
    page: fc.Page,
    sort: str = "due_on",
    status: str | None = None,
    policy_ref: str | None = None,
    horse_ref: str | None = None,
    due_before: str | None = None,
) -> dict[str, object]:
    """Paged renewals; exact filters, allow-list sort, bound params."""
    return fc.listing(
        store,
        alias="r",
        from_where=_FROM,
        select=_SELECT,
        view=renewal_view,
        page=page,
        sort=sort,
        sorts=_SORTS,
        choices=(("r.status", status, RENEWAL_STATUSES),),
        refs=(("p.ref", policy_ref, "policy ref"), ("h.ref", horse_ref, "horse ref")),
        before=("r.due_on", due_before, "due_before"),
    )


def accept_renewal(
    store: Store,
    *,
    actor: str,
    ref: str,
    policy_number: str,
    decided_on: str,
    starts_on: str | None = None,
    ends_on: str | None = None,
) -> dict[str, object]:
    """Accept an offer: successor draft at the offered premium,
    coverage copied, term defaulting to the old length."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    number = require_text(policy_number, "policy_number", max_length=60)
    decided = parse_iso_date(decided_on, "decided_on")
    with store.transaction() as conn:
        row = fetch_renewal(conn, ref)
        ic.require_status(row, "renewal", "offered")
        old = dict(
            conn.execute(
                "SELECT * FROM insurance_policies WHERE id = ?", (row["policy_id"],)
            ).fetchone()
        )
        starts = (
            parse_iso_date(starts_on, "starts_on")
            if starts_on is not None
            else fc.add_days(str(old["ends_on"]), 1)
        )
        term_days = fc.days_between(str(old["starts_on"]), str(old["ends_on"]))
        ends = (
            parse_iso_date(ends_on, "ends_on")
            if ends_on is not None
            else fc.add_days(starts, term_days)
        )
        if ends <= starts:
            raise ValidationError("ends_on must follow starts_on", detail=ends)
        ic.check_policy_number(conn, old["insurer"], number)
        successor_ref = fc.new_reference("POL")
        successor_id = ic.insert(
            conn,
            "insurance_policies",
            {
                "ref": successor_ref,
                "horse_id": old["horse_id"],
                "owner_id": old["owner_id"],
                "insurer": old["insurer"],
                "policy_number": number,
                "status": "draft",
                "starts_on": starts,
                "ends_on": ends,
                "premium_cents": row["offered_premium_cents"],
                "sum_insured_cents": old["sum_insured_cents"],
                "excess_cents": old["excess_cents"],
            },
            who,
            stamp,
        )
        for line in conn.execute(
            "SELECT * FROM insurance_coverage WHERE policy_id = ?"
            " AND status = 'active' ORDER BY kind",
            (old["id"],),
        ).fetchall():
            ic.insert(
                conn,
                "insurance_coverage",
                {
                    "ref": fc.new_reference("COV"),
                    "policy_id": successor_id,
                    "kind": line["kind"],
                    "status": "active",
                    "limit_cents": line["limit_cents"],
                    "excess_cents": line["excess_cents"],
                    "waiting_days": line["waiting_days"],
                    "note": line["note"],
                },
                who,
                stamp,
            )
        ic.move(
            conn,
            "renewal",
            row,
            "accepted",
            {"successor_policy_id": successor_id, "decided_on": decided},
            who,
            stamp,
            "insurance.renewal.accept",
            {"successor_ref": successor_ref, "decided_on": decided},
        )
        ic.audit(
            conn,
            who,
            "insurance.policy.add",
            successor_ref,
            {
                "renewal_ref": ref,
                "policy_ref": old["ref"],
                "premium_cents": row["offered_premium_cents"],
            },
            stamp,
        )
        return renewal_view(fetch_renewal(conn, ref))


def decline_renewal(
    store: Store, *, actor: str, ref: str, decided_on: str, note: str | None = None
) -> dict[str, object]:
    """Pending/offered to declined; the policy itself is untouched."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    decided = parse_iso_date(decided_on, "decided_on")
    clean_note = optional_text(note, "note", max_length=500)
    with store.transaction() as conn:
        row = fetch_renewal(conn, ref)
        ic.move(
            conn,
            "renewal",
            row,
            "declined",
            {"decided_on": decided, "note": clean_note},
            who,
            stamp,
            "insurance.renewal.decline",
            {"decided_on": decided},
        )
        return renewal_view(fetch_renewal(conn, ref))


def expire_renewal(store: Store, *, actor: str, ref: str, on: str) -> dict[str, object]:
    """Pending/offered to expired once the due day has passed."""
    who, stamp, day = require_actor(actor), fc.utc_now_iso(), parse_iso_date(on, "on")
    with store.transaction() as conn:
        row = fetch_renewal(conn, ref)
        if day <= str(row["due_on"]):
            raise ConflictError("renewal is not past due", detail=str(row["due_on"]))
        ic.move(
            conn,
            "renewal",
            row,
            "expired",
            {"decided_on": day},
            who,
            stamp,
            "insurance.renewal.expire",
            {"on": day},
        )
        return renewal_view(fetch_renewal(conn, ref))
