"""Facility costs: record, void, list, and spend inputs.

A cost is a positive USD-cent line pinned to one asset and
optionally to the work order and contractor that caused it; the
three must agree with each other. Voiding keeps the row with a
reason and excludes it from every total. See docs/facilities.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.facility_common import (
    Page,
    choice_filters,
    fetch_joined,
    fetch_ref,
    label_fields,
    meta,
    new_reference,
    paged_view,
    ref_filter,
    update_row,
    utc_now_iso,
    where_of,
)
from hoofline.facility_common import audit as record_audit
from hoofline.facility_common import note_rule as _note_rule
from hoofline.schema.facility_migrations import COST_KINDS, COST_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
)
from hoofline.validation import require_text as _require_text

_FROM = (
    "facility_costs f JOIN facility_assets a ON a.id = f.asset_id"
    " LEFT JOIN facility_work_orders w ON w.id = f.work_order_id"
    " LEFT JOIN facility_contractors c ON c.id = f.contractor_id"
)
_SELECT = (
    "SELECT f.*, a.ref AS asset_ref, a.name AS asset_name,"
    " w.ref AS work_order_ref, c.ref AS contractor_ref,"
    " c.name AS contractor_name FROM " + _FROM
)


def cost_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        **label_fields(row, "asset"),
        "work_order_ref": row.get("work_order_ref"),
        **label_fields(row, "contractor"),
        "kind": str(row["kind"]),
        "status": str(row["status"]),
        "amount_cents": int(str(row["amount_cents"])),
        "incurred_on": str(row["incurred_on"]),
        "description": str(row["description"]),
        "invoice_ref": row["invoice_ref"],
        "void_reason": row["void_reason"],
        **meta(row),
    }


def fetch_cost(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined cost row by ref; NotFoundError when absent."""
    return fetch_joined(conn, "facility cost", ref, _SELECT, "f")


def _resolve_links(
    conn: sqlite3.Connection, asset_ref: str, work_ref: str | None, contractor_ref: str | None
) -> tuple[dict[str, object], dict[str, object] | None, dict[str, object] | None]:
    """Asset/work/contractor rows that agree with each other.

    A cost on a work order inherits its contractor when none is
    named; naming a different one, a different asset, cancelled
    work, or an archived contractor are all conflicts.
    """
    asset = fetch_ref(conn, "facility asset", asset_ref)
    work = fetch_ref(conn, "work order", work_ref) if work_ref else None
    contractor = fetch_ref(conn, "contractor", contractor_ref) if contractor_ref else None
    if work is not None:
        if int(str(work["asset_id"])) != int(str(asset["id"])):
            raise ConflictError("work order belongs to a different asset", detail=str(work["ref"]))
        if work["status"] == "cancelled":
            raise ConflictError("cancelled work order takes no costs", detail=str(work["ref"]))
        if contractor is None and work["contractor_id"] is not None:
            row = conn.execute(
                "SELECT * FROM facility_contractors WHERE id = ?", (work["contractor_id"],)
            ).fetchone()
            contractor = dict(row) if row else None
        elif (
            contractor is not None
            and work["contractor_id"] is not None
            and int(str(contractor["id"])) != int(str(work["contractor_id"]))
        ):
            raise ConflictError(
                "contractor does not match the work order", detail=str(contractor["ref"])
            )
    if contractor is not None and contractor["status"] == "archived":
        raise ConflictError("archived contractor takes no new costs", detail=str(contractor["ref"]))
    return asset, work, contractor


def add_cost(
    store: Store,
    *,
    actor: str,
    asset_ref: str,
    work_ref: str | None,
    contractor_ref: str | None,
    kind: str,
    amount_cents: int,
    incurred_on: str,
    description: str,
    invoice_ref: str | None,
) -> dict[str, object]:
    """Record a positive USD-cent cost against agreeing links."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", COST_KINDS)
    amount = require_money_cents(amount_cents, "amount_cents")
    if amount == 0:
        raise ValidationError("amount_cents must be positive", detail="0")
    incurred = parse_iso_date(incurred_on, "incurred_on")
    clean_description = _require_text(description, "description", max_length=500)
    clean_invoice = optional_text(invoice_ref, "invoice_ref", max_length=60)
    stamp, ref = utc_now_iso(), new_reference("CST")
    with store.transaction() as conn:
        asset, work, contractor = _resolve_links(conn, asset_ref, work_ref, contractor_ref)
        conn.execute(
            "INSERT INTO facility_costs (ref, asset_id, work_order_id, contractor_id,"
            " kind, status, amount_cents, incurred_on, description, invoice_ref,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 'recorded', ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ref,
                asset["id"],
                work["id"] if work else None,
                contractor["id"] if contractor else None,
                clean_kind,
                amount,
                incurred,
                clean_description,
                clean_invoice,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        record_audit(
            conn,
            who,
            "facility.cost.add",
            ref,
            {
                "asset_ref": asset["ref"],
                "work_order_ref": work_ref,
                "contractor_ref": contractor["ref"] if contractor else None,
                "kind": clean_kind,
                "amount_cents": amount,
            },
            stamp,
        )
        return cost_view(fetch_cost(conn, ref))


def get_cost(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return cost_view(fetch_cost(conn, ref))


def void_cost(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Void a recorded cost with a reason; totals exclude it."""
    who = require_actor(actor)
    clean_reason = _note_rule(reason, required=True, label="voided cost")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_cost(conn, ref)
        if row["status"] != "recorded":
            raise ConflictError(f"cost is {row['status']}", detail=ref)
        update_row(
            conn,
            "facility_costs",
            row["id"],
            {"status": "voided", "void_reason": clean_reason},
            stamp=stamp,
            actor=who,
        )
        record_audit(
            conn,
            who,
            "facility.cost.void",
            str(row["ref"]),
            {"reason": clean_reason, "amount_cents": row["amount_cents"]},
            stamp,
        )
        return cost_view(fetch_cost(conn, ref))


_SORTS = {
    "ref": "f.ref",
    "incurred_on": "f.incurred_on",
    "amount_cents": "f.amount_cents",
    "kind": "f.kind",
    "status": "f.status",
}


def list_costs(
    store: Store,
    *,
    page: Page,
    sort: str = "incurred_on",
    status: str | None = None,
    kind: str | None = None,
    asset_ref: str | None = None,
    work_ref: str | None = None,
    contractor_ref: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Paged costs; incurred window is inclusive both ends."""
    clauses, params = choice_filters(
        (("f.status", status, COST_STATUSES), ("f.kind", kind, COST_KINDS))
    )
    ref_filter(clauses, params, "a.ref", asset_ref, "asset ref")
    ref_filter(clauses, params, "w.ref", work_ref, "work order ref")
    ref_filter(clauses, params, "c.ref", contractor_ref, "contractor ref")
    start = parse_iso_date(from_on, "from_on") if from_on is not None else None
    end = parse_iso_date(to_on, "to_on") if to_on is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not precede from_on", detail=end)
    if start is not None:
        clauses.append("f.incurred_on >= ?")
        params.append(start)
    if end is not None:
        clauses.append("f.incurred_on <= ?")
        params.append(end)
    where = where_of(clauses)
    return paged_view(
        store,
        alias="f",
        from_where=_FROM + where,
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        select=_SELECT,
        where=where,
        view=cost_view,
    )
