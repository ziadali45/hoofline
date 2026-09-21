"""Insurance policies: create, show, list, and lifecycle moves.

Draft to active needs coverage and no other active policy for the
horse; lapsed reinstates, expired/cancelled are terminal.
See ``docs/insurance.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import insurance_common as ic
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.insurance_migrations import POLICY_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_money_cents,
    require_text,
)

_FROM = "insurance_policies p JOIN horses h ON h.id = p.horse_id JOIN owners o ON o.id = p.owner_id"
_SELECT = (
    "SELECT p.*, h.ref AS horse_ref, h.name AS horse_name,"
    " o.ref AS owner_ref, o.display_name AS owner_name,"
    " (SELECT COUNT(*) FROM insurance_coverage c WHERE c.policy_id = p.id"
    " AND c.status = 'active') AS active_coverage_count,"
    " (SELECT COUNT(*) FROM insurance_claims k WHERE k.policy_id = p.id"
    " AND k.status IN " + ic.OPEN_CLAIMS_SQL + ") AS open_claim_count FROM " + _FROM
)


def policy_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        **fc.label_fields(row, "horse"),
        **fc.label_fields(row, "owner"),
        "insurer": str(row["insurer"]),
        "policy_number": str(row["policy_number"]),
        "status": str(row["status"]),
        "starts_on": str(row["starts_on"]),
        "ends_on": str(row["ends_on"]),
        "premium_cents": int(str(row["premium_cents"])),
        "sum_insured_cents": int(str(row["sum_insured_cents"])),
        "excess_cents": int(str(row["excess_cents"])),
        "status_note": row["status_note"],
        "cancel_reason": row["cancel_reason"],
        "active_coverage_count": int(str(row.get("active_coverage_count") or 0)),
        "open_claim_count": int(str(row.get("open_claim_count") or 0)),
        **fc.meta(row),
    }


def fetch_policy(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined policy row by ref; NotFoundError when absent."""
    return ic.fetch_joined(conn, "policy", ref, _SELECT, "p")


def add_policy(
    store: Store,
    *,
    actor: str,
    horse_ref: str,
    owner_ref: str,
    insurer: str,
    policy_number: str,
    starts_on: str,
    ends_on: str,
    premium_cents: int,
    sum_insured_cents: int,
    excess_cents: int,
) -> dict[str, object]:
    """Create a draft policy for one horse and policyholder owner.

    A deceased horse or archived owner takes no new policy, the
    term must run forwards, excess stays below the sum insured,
    and one insurer never reuses a policy number.
    """
    who = require_actor(actor)
    clean_insurer = require_text(insurer, "insurer", max_length=120)
    number = require_text(policy_number, "policy_number", max_length=60)
    starts, ends = parse_iso_date(starts_on, "starts_on"), parse_iso_date(ends_on, "ends_on")
    if ends <= starts:
        raise ValidationError("ends_on must follow starts_on", detail=ends)
    premium = ic.positive_cents(premium_cents, "premium_cents")
    total = ic.positive_cents(sum_insured_cents, "sum_insured_cents")
    excess = require_money_cents(excess_cents, "excess_cents")
    if excess >= total:
        raise ValidationError("excess_cents must stay below sum_insured_cents", detail=str(excess))
    stamp, ref = fc.utc_now_iso(), fc.new_reference("POL")
    with store.transaction() as conn:
        horse = ic.fetch_ref(conn, "horse", horse_ref)
        owner = ic.fetch_ref(conn, "owner", owner_ref)
        if horse["status"] == "deceased":
            raise ConflictError("deceased horse takes no new policy", detail=horse_ref)
        if owner["status"] == "archived":
            raise ConflictError("archived owner takes no new policy", detail=owner_ref)
        ic.check_policy_number(conn, clean_insurer, number)
        ic.create(
            conn,
            "insurance_policies",
            {
                "ref": ref,
                "horse_id": horse["id"],
                "owner_id": owner["id"],
                "insurer": clean_insurer,
                "policy_number": number,
                "status": "draft",
                "starts_on": starts,
                "ends_on": ends,
                "premium_cents": premium,
                "sum_insured_cents": total,
                "excess_cents": excess,
            },
            who,
            stamp,
            "insurance.policy.add",
            ref,
            {
                "horse_ref": horse_ref,
                "owner_ref": owner_ref,
                "insurer": clean_insurer,
                "premium_cents": premium,
                "sum_insured_cents": total,
            },
        )
        return policy_view(fetch_policy(conn, ref))


def get_policy(store: Store, ref: str) -> dict[str, object]:
    return ic.get_joined(store, "policy", ref, _SELECT, "p", policy_view)


_SORTS = {
    "ref": "p.ref",
    "insurer": "p.insurer",
    "status": "p.status",
    "starts_on": "p.starts_on",
    "ends_on": "p.ends_on",
    "premium_cents": "p.premium_cents",
    "sum_insured_cents": "p.sum_insured_cents",
}


def list_policies(
    store: Store,
    *,
    page: fc.Page,
    sort: str = "ends_on",
    status: str | None = None,
    horse_ref: str | None = None,
    owner_ref: str | None = None,
    insurer: str | None = None,
    expiring_before: str | None = None,
) -> dict[str, object]:
    """Paged policies; exact filters, allow-list sort, bound params."""
    extra: tuple[list[str], list[object]] | None = (
        (["p.insurer = ?"], [require_text(insurer, "insurer", max_length=120)])
        if insurer is not None
        else None
    )
    return fc.listing(
        store,
        alias="p",
        from_where=_FROM,
        select=_SELECT,
        view=policy_view,
        page=page,
        sort=sort,
        sorts=_SORTS,
        choices=(("p.status", status, POLICY_STATUSES),),
        refs=(("h.ref", horse_ref, "horse ref"), ("o.ref", owner_ref, "owner ref")),
        before=("p.ends_on", expiring_before, "expiring_before"),
        extra=extra,
    )


def _check_activatable(
    conn: sqlite3.Connection, row: dict[str, object], on: str, exclude_id: object = None
) -> None:
    """In-term, covered, and the horse's only active policy."""
    if not str(row["starts_on"]) <= on <= str(row["ends_on"]):
        raise ConflictError("activation day outside policy term", detail=on)
    if not int(str(row["active_coverage_count"])):
        raise ConflictError("policy needs active coverage to activate", detail=str(row["ref"]))
    others = ic.exists(
        conn,
        "SELECT COUNT(*) FROM insurance_policies WHERE horse_id = ?"
        " AND status = 'active' AND id != ? AND id != ?",
        (row["horse_id"], row["id"], exclude_id or -1),
    )
    if others:
        raise ConflictError("horse already has an active policy", detail=str(row["ref"]))


def activate_policy(
    store: Store, *, actor: str, ref: str, on: str | None = None
) -> dict[str, object]:
    """Draft to active; completes an accepted renewal, expiring its predecessor."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    with store.transaction() as conn:
        row = fetch_policy(conn, ref)
        day = parse_iso_date(on, "on") if on is not None else str(row["starts_on"])
        renewal = conn.execute(
            "SELECT * FROM insurance_renewals"
            " WHERE successor_policy_id = ? AND status = 'accepted'",
            (row["id"],),
        ).fetchone()
        _check_activatable(conn, row, day, renewal["policy_id"] if renewal else None)
        if renewal is not None:
            old = dict(
                conn.execute(
                    "SELECT * FROM insurance_policies WHERE id = ?", (renewal["policy_id"],)
                ).fetchone()
            )
            if old["status"] in ("active", "lapsed"):
                ic.move(
                    conn,
                    "policy",
                    old,
                    "expired",
                    {"status_note": None},
                    who,
                    stamp,
                    "insurance.policy.expire",
                    {"on": day},
                )
        ic.move(
            conn,
            "policy",
            row,
            "active",
            {"status_note": None},
            who,
            stamp,
            "insurance.policy.activate",
            {"on": day},
        )
        if renewal is not None:
            fc.update_row(
                conn,
                "insurance_renewals",
                renewal["id"],
                {"status": "completed"},
                stamp=stamp,
                actor=who,
            )
            ic.audit(
                conn,
                who,
                "insurance.renewal.complete",
                str(renewal["ref"]),
                {"policy_ref": old["ref"], "successor_ref": ref},
                stamp,
            )
        return policy_view(fetch_policy(conn, ref))


def lapse_policy(store: Store, *, actor: str, ref: str, note: str) -> dict[str, object]:
    """Active to lapsed with a reason; the term stays for reinstatement."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    clean = ic.required_note(note, "lapsed policy")
    with store.transaction() as conn:
        row = fetch_policy(conn, ref)
        ic.move(
            conn,
            "policy",
            row,
            "lapsed",
            {"status_note": clean},
            who,
            stamp,
            "insurance.policy.lapse",
            {"note": clean},
        )
        return policy_view(fetch_policy(conn, ref))


def reinstate_policy(store: Store, *, actor: str, ref: str, on: str) -> dict[str, object]:
    """Lapsed back to active inside the term, still uniquely active."""
    who, stamp, day = require_actor(actor), fc.utc_now_iso(), parse_iso_date(on, "on")
    with store.transaction() as conn:
        row = fetch_policy(conn, ref)
        ic.require_status(row, "policy", "lapsed")
        _check_activatable(conn, row, day)
        ic.move(
            conn,
            "policy",
            row,
            "active",
            {"status_note": None},
            actor=who,
            stamp=stamp,
            action="insurance.policy.reinstate",
            detail={"on": day},
        )
        return policy_view(fetch_policy(conn, ref))


def expire_policy(store: Store, *, actor: str, ref: str, on: str) -> dict[str, object]:
    """Active/lapsed to expired, only once the term has ended."""
    who, stamp, day = require_actor(actor), fc.utc_now_iso(), parse_iso_date(on, "on")
    with store.transaction() as conn:
        row = fetch_policy(conn, ref)
        if day <= str(row["ends_on"]):
            raise ConflictError("policy term has not ended", detail=str(row["ends_on"]))
        ic.move(
            conn,
            "policy",
            row,
            "expired",
            {"status_note": None},
            who,
            stamp,
            "insurance.policy.expire",
            {"on": day},
        )
        return policy_view(fetch_policy(conn, ref))


def cancel_policy(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Cancel with a reason; open claims block cancellation."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    clean = ic.required_note(reason, "cancelled policy")
    with store.transaction() as conn:
        row = fetch_policy(conn, ref)
        if int(str(row["open_claim_count"])):
            raise ConflictError("policy has open claims", detail=ref)
        ic.move(
            conn,
            "policy",
            row,
            "cancelled",
            {"cancel_reason": clean, "status_note": None},
            who,
            stamp,
            "insurance.policy.cancel",
            {"reason": clean},
        )
        return policy_view(fetch_policy(conn, ref))
