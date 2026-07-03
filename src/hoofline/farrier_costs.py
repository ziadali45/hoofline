"""Care costs: USD-cent ledger lines against a visit or a chart."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline import validation as _v
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.farrier_migrations import COST_KINDS, COST_METHODS, COST_STATUSES
from hoofline.store import Store

optional_text, parse_iso_date = _v.optional_text, _v.parse_iso_date
require_actor, require_choice, require_text = _v.require_actor, _v.require_choice, _v.require_text

_FROM = (
    "care_costs k LEFT JOIN farrier_visits v ON v.id = k.visit_id"
    " LEFT JOIN dental_charts d ON d.id = k.chart_id"
    " LEFT JOIN horses h ON h.id = COALESCE(v.horse_id, d.horse_id)"
)
_SELECT = (
    "SELECT k.*, v.ref AS visit_ref, d.ref AS chart_ref,"
    " h.ref AS horse_ref, h.name AS horse_name FROM " + _FROM
)


def cost_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "visit_ref": row.get("visit_ref"),
        "chart_ref": row.get("chart_ref"),
        **fc.label_fields(row, "horse"),
        "kind": str(row["kind"]),
        "amount_cents": int(str(row["amount_cents"])),
        "charged_on": str(row["charged_on"]),
        "method": str(row["method"]),
        "payee": str(row["payee"]),
        "external_ref": row["external_ref"],
        "status": str(row["status"]),
        "void_reason": row["void_reason"],
        **fc.meta(row),
    }


def fetch_cost(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined cost row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "care cost", ref, _SELECT, "k")


def record_cost(
    store: Store,
    *,
    actor: str,
    kind: str,
    amount_cents: int,
    charged_on: str,
    method: str,
    payee: str,
    visit_ref: str | None = None,
    chart_ref: str | None = None,
    external_ref: str | None = None,
) -> dict[str, object]:
    """Ledger one cost against a completed visit or finalized chart.

    Exactly one parent; farrier kind needs a visit, dental kind a
    chart; the charge cannot predate the work; external refs unique.
    """
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", COST_KINDS)
    amount = fr.positive_cents(amount_cents, "amount_cents")
    day = parse_iso_date(charged_on, "charged_on")
    clean_method = require_choice(method, "method", COST_METHODS)
    clean_payee = require_text(payee, "payee", max_length=120)
    external = optional_text(external_ref, "external_ref", max_length=80)
    if (visit_ref is None) == (chart_ref is None):
        raise ValidationError("exactly one of visit_ref/chart_ref is required")
    if clean_kind == "farrier" and visit_ref is None:
        raise ValidationError("farrier cost needs a visit_ref", detail=clean_kind)
    if clean_kind == "dental" and chart_ref is None:
        raise ValidationError("dental cost needs a chart_ref", detail=clean_kind)
    stamp, ref = fc.utc_now_iso(), fc.new_reference("CST")
    with store.transaction() as conn:
        visit_id = chart_id = None
        if visit_ref is not None:
            visit = fr.fetch_ref(conn, "farrier visit", visit_ref)
            fr.require_status(visit, "farrier visit", "completed")
            if day < str(visit["completed_on"]):
                raise ValidationError("charged_on must not precede completed_on", detail=day)
            visit_id = visit["id"]
        if chart_ref is not None:
            chart = fr.fetch_ref(conn, "dental chart", chart_ref)
            fr.require_status(chart, "dental chart", "finalized")
            if day < str(chart["charted_on"]):
                raise ValidationError("charged_on must not precede charted_on", detail=day)
            chart_id = chart["id"]
        if external is not None and fr.exists(
            conn, "SELECT COUNT(*) FROM care_costs WHERE external_ref = ?", (external,)
        ):
            raise ConflictError("external_ref already recorded", detail=external)
        fr.create(
            conn,
            "care_costs",
            {
                "ref": ref,
                "visit_id": visit_id,
                "chart_id": chart_id,
                "kind": clean_kind,
                "amount_cents": amount,
                "charged_on": day,
                "method": clean_method,
                "payee": clean_payee,
                "external_ref": external,
                "status": "recorded",
            },
            who,
            stamp,
            "farrier.cost.record",
            ref,
            {
                "visit_ref": visit_ref,
                "chart_ref": chart_ref,
                "kind": clean_kind,
                "amount_cents": amount,
            },
        )
        return cost_view(fetch_cost(conn, ref))


def void_cost(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Void a recorded cost with a reason; totals exclude voided lines."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    clean = fr.required_note(reason, "voided care cost")
    with store.transaction() as conn:
        row = fetch_cost(conn, ref)
        fr.require_status(row, "care cost", "recorded")
        fc.audited_update(
            conn,
            "care_costs",
            row["id"],
            {"status": "voided", "void_reason": clean},
            who,
            stamp,
            fr.audit,
            "farrier.cost.void",
            ref,
            {"reason": clean, "amount_cents": row["amount_cents"]},
        )
        return cost_view(fetch_cost(conn, ref))


def get_cost(store: Store, ref: str) -> dict[str, object]:
    return fr.get_joined(store, "care cost", ref, _SELECT, "k", cost_view)


_SORTS = {
    "ref": "k.ref",
    "charged_on": "k.charged_on",
    "amount_cents": "k.amount_cents",
    "kind": "k.kind",
    "status": "k.status",
}


def list_costs(
    store: Store,
    *,
    page: fc.Page,
    sort: str = "charged_on",
    status: str | None = None,
    kind: str | None = None,
    method: str | None = None,
    visit_ref: str | None = None,
    chart_ref: str | None = None,
    horse_ref: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Paged costs; exact filters plus a charged-date window."""
    return fc.listing(
        store,
        alias="k",
        from_where=_FROM,
        select=_SELECT,
        view=cost_view,
        page=page,
        sort=sort,
        sorts=_SORTS,
        choices=(
            ("k.status", status, COST_STATUSES),
            ("k.kind", kind, COST_KINDS),
            ("k.method", method, COST_METHODS),
        ),
        refs=(
            ("v.ref", visit_ref, "visit ref"),
            ("d.ref", chart_ref, "chart ref"),
            ("h.ref", horse_ref, "horse ref"),
        ),
        window=("k.charged_on", from_on, to_on),
    )
