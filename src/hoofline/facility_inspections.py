"""Facility inspections: schedule, complete, cancel, due cycle.

At most one live (scheduled) inspection per asset and kind, held
by a partial unique index. Completing with ``pass``/``advisory``
schedules the next due date from the asset's interval; ``fail``
takes the asset out of service as unsafe and can raise urgent
follow-up work in the same transaction. See docs/facilities.md.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
from hoofline.facility_common import (
    FAIL_DUE_DAYS,
    Page,
    add_days,
    audit,
    choice_filters,
    days_between,
    fetch_joined,
    fetch_ref,
    label_fields,
    new_reference,
    note_rule,
    paged_view,
    parse_today,
    ref_filter,
    update_row,
    utc_now_iso,
    where_of,
)
from hoofline.facility_common import meta as _meta
from hoofline.facility_work import insert_work
from hoofline.schema.facility_migrations import (
    INSPECTION_KINDS,
    INSPECTION_RESULTS,
    INSPECTION_STATUSES,
)
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_bool,
    require_choice,
    require_money_cents,
    require_text,
)

_FROM = (
    "facility_inspections i JOIN facility_assets a ON a.id = i.asset_id"
    " LEFT JOIN facility_work_orders w ON w.id = i.work_order_id"
)
_SELECT = (
    "SELECT i.*, a.ref AS asset_ref, a.name AS asset_name, w.ref AS work_order_ref FROM " + _FROM
)


def inspection_view(row: dict[str, object], *, today: str | None = None) -> dict[str, object]:
    overdue = bool(today and row["status"] == "scheduled" and str(row["scheduled_on"]) < today)
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        **label_fields(row, "asset"),
        "work_order_ref": row.get("work_order_ref"),
        "kind": str(row["kind"]),
        "status": str(row["status"]),
        "scheduled_on": str(row["scheduled_on"]),
        "inspector": str(row["inspector"]),
        "result": row["result"],
        "completed_on": row["completed_on"],
        "findings": row["findings"],
        "next_due_on": row["next_due_on"],
        "cancel_reason": row["cancel_reason"],
        "overdue": overdue,
        "days_overdue": (days_between(str(row["scheduled_on"]), today) if overdue and today else 0),
        **_meta(row),
    }


def fetch_inspection(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined inspection row by ref; NotFoundError when absent."""
    return fetch_joined(conn, "inspection", ref, _SELECT, "i")


def schedule_inspection(
    store: Store, *, actor: str, asset_ref: str, kind: str, scheduled_on: str, inspector: str
) -> dict[str, object]:
    """Schedule one inspection; one live per asset and kind."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", INSPECTION_KINDS)
    scheduled = parse_iso_date(scheduled_on, "scheduled_on")
    clean_inspector = require_text(inspector, "inspector", max_length=120)
    stamp, ref = utc_now_iso(), new_reference("INSP")
    with store.transaction() as conn:
        asset = fetch_ref(conn, "facility asset", asset_ref)
        if asset["status"] == "retired":
            raise ConflictError("retired asset takes no inspections", detail=str(asset["ref"]))
        live = conn.execute(
            "SELECT ref FROM facility_inspections WHERE asset_id = ? AND kind = ?"
            " AND status = 'scheduled'",
            (asset["id"], clean_kind),
        ).fetchone()
        if live:
            raise ConflictError(
                "a live inspection of this kind already exists", detail=str(live[0])
            )
        conn.execute(
            "INSERT INTO facility_inspections (ref, asset_id, kind, status, scheduled_on,"
            " inspector, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 'scheduled', ?, ?, ?, ?, ?, ?)",
            (ref, asset["id"], clean_kind, scheduled, clean_inspector, stamp, who, stamp, who),
        )
        audit(
            conn,
            who,
            "facility.inspection.schedule",
            ref,
            {
                "asset_ref": asset["ref"],
                "kind": clean_kind,
                "scheduled_on": scheduled,
                "inspector": clean_inspector,
            },
            stamp,
        )
        return inspection_view(fetch_inspection(conn, ref))


def get_inspection(store: Store, ref: str, *, today: str | None = None) -> dict[str, object]:
    with store.transaction() as conn:
        return inspection_view(fetch_inspection(conn, ref), today=parse_today(today))


def _apply_result(
    conn: sqlite3.Connection,
    asset: dict[str, object],
    result: str,
    findings: str | None,
    *,
    stamp: str,
    actor: str,
) -> None:
    """Move the asset to match an inspection result.

    ``fail`` parks it unsafe/out_of_service with the findings as
    the status note; ``advisory`` downgrades a good asset to fair;
    ``pass`` clears an unsafe asset back to fair/maintenance so a
    human still returns it to service explicitly.
    """
    fields: dict[str, object]
    if result == "fail":
        fields = {"condition": "unsafe", "status": "out_of_service", "status_note": findings}
    elif result == "advisory" and asset["condition"] == "good":
        fields = {"condition": "fair"}
    elif result == "pass" and asset["condition"] == "unsafe":
        fields = {"condition": "fair", "status": "maintenance", "status_note": None}
    else:
        return
    if asset["status"] != "retired":
        update_row(conn, "facility_assets", asset["id"], fields, stamp=stamp, actor=actor)


def complete_inspection(
    store: Store,
    *,
    actor: str,
    ref: str,
    result: str,
    completed_on: str,
    findings: str | None,
    raise_work: bool = False,
    estimated_cents: int = 0,
) -> dict[str, object]:
    """Complete a scheduled inspection; fail/advisory need
    findings, and a failure can raise follow-up work atomically."""
    who = require_actor(actor)
    clean_result = require_choice(result, "result", INSPECTION_RESULTS)
    completed = parse_iso_date(completed_on, "completed_on")
    clean_findings = optional_text(findings, "findings", max_length=1000)
    if clean_result != "pass" and clean_findings is None:
        raise ConflictError(f"{clean_result} inspection requires findings", detail=ref)
    want_work = require_bool(raise_work, "raise_work")
    estimated = require_money_cents(estimated_cents, "estimated_cents")
    if want_work and clean_result != "fail":
        raise ValidationError("only a failed inspection raises work", detail=clean_result)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_inspection(conn, ref)
        if row["status"] != "scheduled":
            raise ConflictError(f"inspection is {row['status']}", detail=ref)
        asset = fetch_ref(conn, "facility asset", str(row["asset_ref"]))
        interval = asset["inspection_interval_days"]
        next_due = (
            add_days(completed, int(str(interval)))
            if interval is not None and clean_result != "fail"
            else None
        )
        work_ref = None
        if want_work:
            work_ref = insert_work(
                conn,
                actor=who,
                asset=asset,
                title=f"Inspection failure: {asset['name']}",
                description=clean_findings,
                priority="urgent" if row["kind"] == "safety" else "high",
                due_on=add_days(completed, FAIL_DUE_DAYS),
                estimated_cents=estimated,
                stamp=stamp,
            )
        work_id = fetch_ref(conn, "work order", work_ref)["id"] if work_ref else None
        _apply_result(conn, asset, clean_result, clean_findings, stamp=stamp, actor=who)
        update_row(
            conn,
            "facility_inspections",
            row["id"],
            {
                "status": "completed",
                "result": clean_result,
                "completed_on": completed,
                "findings": clean_findings,
                "next_due_on": next_due,
                "work_order_id": work_id,
            },
            stamp=stamp,
            actor=who,
        )
        audit(
            conn,
            who,
            "facility.inspection.complete",
            str(row["ref"]),
            {"result": clean_result, "next_due_on": next_due, "work_order_ref": work_ref},
            stamp,
        )
        return inspection_view(fetch_inspection(conn, ref))


def cancel_inspection(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Cancel a scheduled inspection with a reason."""
    who = require_actor(actor)
    clean_reason = note_rule(reason, required=True, label="cancelled inspection")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_inspection(conn, ref)
        if row["status"] != "scheduled":
            raise ConflictError(f"inspection is {row['status']}", detail=ref)
        update_row(
            conn,
            "facility_inspections",
            row["id"],
            {"status": "cancelled", "cancel_reason": clean_reason},
            stamp=stamp,
            actor=who,
        )
        audit(
            conn,
            who,
            "facility.inspection.cancel",
            str(row["ref"]),
            {"reason": clean_reason},
            stamp,
        )
        return inspection_view(fetch_inspection(conn, ref))


def next_inspection_due(conn: sqlite3.Connection, asset: dict[str, object]) -> str | None:
    """When the asset's next periodic inspection falls due.

    Null without an interval. Never inspected: installed plus
    interval. Last completed pass/advisory: its ``next_due_on``.
    Last completed fail: that day itself, reinspection is due now.
    """
    interval = asset["inspection_interval_days"]
    if interval is None:
        return None
    row = conn.execute(
        "SELECT result, completed_on, next_due_on FROM facility_inspections"
        " WHERE asset_id = ? AND status = 'completed'"
        " ORDER BY completed_on DESC, id DESC LIMIT 1",
        (asset["id"],),
    ).fetchone()
    if row is None:
        return add_days(str(asset["installed_on"]), int(str(interval)))
    if row[0] == "fail":
        return str(row[1])
    return str(row[2]) if row[2] is not None else add_days(str(row[1]), int(str(interval)))


_SORTS = {
    "ref": "i.ref",
    "scheduled_on": "i.scheduled_on",
    "completed_on": "i.completed_on",
    "next_due_on": "i.next_due_on",
    "kind": "i.kind",
    "status": "i.status",
}


def list_inspections(
    store: Store,
    *,
    page: Page,
    sort: str = "scheduled_on",
    status: str | None = None,
    kind: str | None = None,
    result: str | None = None,
    asset_ref: str | None = None,
    overdue_on: str | None = None,
) -> dict[str, object]:
    """Paged inspections; ``overdue_on`` keeps scheduled past due."""
    clauses, params = choice_filters(
        (
            ("i.status", status, INSPECTION_STATUSES),
            ("i.kind", kind, INSPECTION_KINDS),
            ("i.result", result, INSPECTION_RESULTS),
        )
    )
    ref_filter(clauses, params, "a.ref", asset_ref, "asset ref")
    if overdue_on is not None:
        clauses.append("i.status = 'scheduled' AND i.scheduled_on < ?")
        params.append(parse_iso_date(overdue_on, "overdue_on"))
    where = where_of(clauses)
    return paged_view(
        store,
        alias="i",
        from_where=_FROM + where,
        params=params,
        page=page,
        sort=sort,
        sorts=_SORTS,
        select=_SELECT,
        where=where,
        view=lambda row: inspection_view(row, today=overdue_on),
    )
