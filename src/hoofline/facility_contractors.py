"""Facility contractors: create, show, list, lifecycle moves.

A contractor carries a trade, an hourly USD-cent rate, and an
insurance expiry; assignment to a work order refuses suspended
or archived contractors and insurance that does not cover the
scheduled day (see ``facility_common.check_contractor_assignable``).
Archiving is refused while live work is still assigned.
See ``docs/facilities.md``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError
from hoofline.facility_common import (
    CONTRACTOR_TRANSITIONS,
    Page,
    check_transition,
    choice_filters,
    fetch_ref,
    meta,
    new_reference,
    paged_view,
    update_row,
    utc_now_iso,
    where_of,
)
from hoofline.facility_common import audit as contractor_audit
from hoofline.facility_common import get_view as _get_view
from hoofline.schema.facility_migrations import CONTRACTOR_STATUSES, TRADES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_email,
    require_money_cents,
    require_phone,
    require_text,
)


def contractor_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "name": str(row["name"]),
        "trade": str(row["trade"]),
        "email": row["email"],
        "phone": row["phone"],
        "status": str(row["status"]),
        "hourly_cents": int(str(row["hourly_cents"])),
        "insurance_expires_on": row["insurance_expires_on"],
        "license_no": row["license_no"],
        **meta(row),
    }


def add_contractor(
    store: Store,
    *,
    actor: str,
    name: str,
    trade: str,
    email: str | None,
    phone: str | None,
    hourly_cents: int,
    insurance_expires_on: str | None,
    license_no: str | None,
) -> dict[str, object]:
    """Create an active contractor; email is unique when present."""
    who = require_actor(actor)
    clean_name = require_text(name, "name", max_length=120)
    clean_trade = require_choice(trade, "trade", TRADES)
    clean_email = require_email(email) if email is not None else None
    clean_phone = require_phone(phone) if phone is not None else None
    hourly = require_money_cents(hourly_cents, "hourly_cents")
    insurance = (
        None
        if insurance_expires_on is None
        else parse_iso_date(insurance_expires_on, "insurance_expires_on")
    )
    license_clean = optional_text(license_no, "license_no", max_length=60)
    stamp, ref = utc_now_iso(), new_reference("CTR")
    with store.transaction() as conn:
        if (
            clean_email is not None
            and conn.execute(
                "SELECT 1 FROM facility_contractors WHERE email = ?", (clean_email,)
            ).fetchone()
        ):
            raise ConflictError("contractor email already exists", detail=clean_email)
        conn.execute(
            "INSERT INTO facility_contractors (ref, name, trade, email, phone, status,"
            " hourly_cents, insurance_expires_on, license_no, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?)",
            (
                ref,
                clean_name,
                clean_trade,
                clean_email,
                clean_phone,
                hourly,
                insurance,
                license_clean,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        contractor_audit(
            conn,
            who,
            "facility.contractor.add",
            ref,
            {"trade": clean_trade, "hourly_cents": hourly, "insurance_expires_on": insurance},
            stamp,
        )
        return contractor_view(fetch_ref(conn, "contractor", ref))


def get_contractor(store: Store, ref: str) -> dict[str, object]:
    return _get_view(store, "contractor", ref, contractor_view)


_SORTS = {
    "ref": "c.ref",
    "name": "c.name",
    "trade": "c.trade",
    "status": "c.status",
    "hourly_cents": "c.hourly_cents",
    "insurance_expires_on": "c.insurance_expires_on",
}


def list_contractors(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    status: str | None = None,
    trade: str | None = None,
    insured_on: str | None = None,
) -> dict[str, object]:
    """Paged contractors; ``insured_on`` keeps cover valid that day."""
    clauses, params = choice_filters(
        (("c.status", status, CONTRACTOR_STATUSES), ("c.trade", trade, TRADES))
    )
    if insured_on is not None:
        clauses.append("c.insurance_expires_on >= ?")
        params.append(parse_iso_date(insured_on, "insured_on"))
    return paged_view(
        store,
        alias="c",
        from_where=f"facility_contractors c{where_of(clauses)}",
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        view=contractor_view,
    )


def set_contractor_status(store: Store, *, actor: str, ref: str, status: str) -> dict[str, object]:
    """Suspend/reactivate/archive; archiving needs no live work."""
    who = require_actor(actor)
    target = require_choice(status, "status", CONTRACTOR_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "contractor", ref)
        check_transition(CONTRACTOR_TRANSITIONS, "contractor", str(row["status"]), target)
        if target == "archived":
            live = conn.execute(
                "SELECT COUNT(*) FROM facility_work_orders WHERE contractor_id = ?"
                " AND status IN ('scheduled', 'in_progress', 'on_hold')",
                (row["id"],),
            ).fetchone()[0]
            if live:
                raise ConflictError("contractor has live assigned work", detail=ref)
        update_row(
            conn, "facility_contractors", row["id"], {"status": target}, stamp=stamp, actor=who
        )
        contractor_audit(
            conn,
            who,
            "facility.contractor.status",
            str(row["ref"]),
            {"from": row["status"], "to": target},
            stamp,
        )
        return contractor_view(fetch_ref(conn, "contractor", ref))


def set_contractor_insurance(
    store: Store, *, actor: str, ref: str, insurance_expires_on: str | None, license_no: str | None
) -> dict[str, object]:
    """Record renewed insurance/licence; archived is frozen."""
    who = require_actor(actor)
    insurance = (
        None
        if insurance_expires_on is None
        else parse_iso_date(insurance_expires_on, "insurance_expires_on")
    )
    license_clean = optional_text(license_no, "license_no", max_length=60)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "contractor", ref)
        if row["status"] == "archived":
            raise ConflictError("archived contractor is frozen", detail=ref)
        update_row(
            conn,
            "facility_contractors",
            row["id"],
            {"insurance_expires_on": insurance, "license_no": license_clean},
            stamp=stamp,
            actor=who,
        )
        contractor_audit(
            conn,
            who,
            "facility.contractor.insurance",
            str(row["ref"]),
            {"from": row["insurance_expires_on"], "to": insurance},
            stamp,
        )
        return contractor_view(fetch_ref(conn, "contractor", ref))
