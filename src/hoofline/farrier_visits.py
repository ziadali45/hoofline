"""Farrier visits: schedule, complete (advancing the cycle), cancel."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline import validation as _v
from hoofline.errors import ConflictError
from hoofline.schema.farrier_migrations import VISIT_STATUSES, WORK_KINDS
from hoofline.store import Store

optional_text, parse_iso_date = _v.optional_text, _v.parse_iso_date
require_actor, require_choice = _v.require_actor, _v.require_choice
require_money_cents = _v.require_money_cents

_FROM, _SELECT = fr.joined_select(
    "farrier_visits",
    "v",
    ", (SELECT ref FROM shoeing_cycles c WHERE c.id = v.cycle_id) AS cycle_ref,"
    " (SELECT COALESCE(SUM(amount_cents), 0) FROM care_costs k"
    " WHERE k.visit_id = v.id AND k.status = 'recorded') AS recorded_cost_cents",
)


def visit_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "cycle_ref": row.get("cycle_ref"),
        **fc.label_fields(row, "horse"),
        **fc.label_fields(row, "professional"),
        "work_kind": str(row["work_kind"]),
        "status": str(row["status"]),
        "scheduled_on": str(row["scheduled_on"]),
        "completed_on": row["completed_on"],
        "cost_cents": row["cost_cents"],
        "findings": row["findings"],
        "cancel_reason": row["cancel_reason"],
        "recorded_cost_cents": int(str(row.get("recorded_cost_cents") or 0)),
        **fc.meta(row),
    }


def fetch_visit(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined visit row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "farrier visit", ref, _SELECT, "v")


def schedule_visit(
    store: Store,
    *,
    actor: str,
    horse_ref: str,
    professional_ref: str,
    scheduled_on: str,
    work_kind: str,
    cycle_ref: str | None = None,
) -> dict[str, object]:
    """Book a farrier attendance, optionally against the live cycle.

    A linked cycle must be the horse's active cycle with the same
    farrier; one scheduled visit per horse per day.
    """
    who = require_actor(actor)
    kind = require_choice(work_kind, "work_kind", WORK_KINDS)
    day = parse_iso_date(scheduled_on, "scheduled_on")
    stamp, ref = fc.utc_now_iso(), fc.new_reference("FAR")
    with store.transaction() as conn:
        horse = fr.check_horse(conn, horse_ref)
        pro = fr.check_pro(conn, professional_ref, "farrier")
        cycle_id = None
        if cycle_ref is not None:
            cycle = fr.fetch_ref(conn, "shoeing cycle", cycle_ref)
            if cycle["horse_id"] != horse["id"] or cycle["professional_id"] != pro["id"]:
                raise ConflictError("cycle belongs to another horse or farrier", detail=cycle_ref)
            fr.require_status(cycle, "shoeing cycle", "active")
            cycle_id = cycle["id"]
        clash = fr.exists(
            conn,
            "SELECT COUNT(*) FROM farrier_visits WHERE horse_id = ?"
            " AND scheduled_on = ? AND status = 'scheduled'",
            (horse["id"], day),
        )
        if clash:
            raise ConflictError("horse already has a visit scheduled that day", detail=day)
        fr.create(
            conn,
            "farrier_visits",
            {
                "ref": ref,
                "cycle_id": cycle_id,
                "horse_id": horse["id"],
                "professional_id": pro["id"],
                "work_kind": kind,
                "status": "scheduled",
                "scheduled_on": day,
            },
            who,
            stamp,
            "farrier.visit.schedule",
            ref,
            {
                "horse_ref": horse_ref,
                "professional_ref": professional_ref,
                "cycle_ref": cycle_ref,
                "work_kind": kind,
                "scheduled_on": day,
            },
        )
        return visit_view(fetch_visit(conn, ref))


def complete_visit(
    store: Store,
    *,
    actor: str,
    ref: str,
    completed_on: str,
    cost_cents: int,
    findings: str | None = None,
) -> dict[str, object]:
    """Complete a visit; an active linked cycle rolls to its next due.

    ``last_shod_on`` becomes the completion day and ``next_due_on``
    that day plus the cycle interval, in the same transaction.
    """
    who, stamp = require_actor(actor), fc.utc_now_iso()
    day = parse_iso_date(completed_on, "completed_on")
    cost = require_money_cents(cost_cents, "cost_cents")
    clean = optional_text(findings, "findings", max_length=1000)
    with store.transaction() as conn:
        row = fetch_visit(conn, ref)
        advanced = False
        if row["cycle_id"] is not None:
            cycle = dict(
                conn.execute(
                    "SELECT * FROM shoeing_cycles WHERE id = ?", (row["cycle_id"],)
                ).fetchone()
            )
            if cycle["status"] == "active":
                if day < str(cycle["starts_on"]):
                    raise ConflictError("completion before cycle starts_on", detail=day)
                due = fc.add_days(day, int(str(cycle["interval_days"])))
                fc.update_row(
                    conn,
                    "shoeing_cycles",
                    cycle["id"],
                    {"last_shod_on": day, "next_due_on": due},
                    stamp=stamp,
                    actor=who,
                )
                advanced = True
        fr.move(
            conn,
            "farrier visit",
            row,
            "completed",
            {"completed_on": day, "cost_cents": cost, "findings": clean},
            who,
            stamp,
            "farrier.visit.complete",
            {"completed_on": day, "cost_cents": cost, "cycle_advanced": advanced},
        )
        return visit_view(fetch_visit(conn, ref))


def _close_visit(store: Store, actor: str, ref: str, target: str, reason: str) -> dict[str, object]:
    who, stamp = require_actor(actor), fc.utc_now_iso()
    clean = fr.required_note(reason, f"{target} visit")
    with store.transaction() as conn:
        row = fetch_visit(conn, ref)
        fr.move(
            conn,
            "farrier visit",
            row,
            target,
            {"cancel_reason": clean},
            who,
            stamp,
            f"farrier.visit.{target}",
            {"reason": clean},
        )
        return visit_view(fetch_visit(conn, ref))


def cancel_visit(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    return _close_visit(store, actor, ref, "cancelled", reason)


def no_show_visit(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    return _close_visit(store, actor, ref, "no_show", reason)


def get_visit(store: Store, ref: str) -> dict[str, object]:
    return fr.get_joined(store, "farrier visit", ref, _SELECT, "v", visit_view)


_SORTS = {
    "ref": "v.ref",
    "status": "v.status",
    "scheduled_on": "v.scheduled_on",
    "completed_on": "v.completed_on",
    "cost_cents": "v.cost_cents",
}


def list_visits(
    store: Store,
    *,
    page: fc.Page,
    sort: str = "scheduled_on",
    status: str | None = None,
    work_kind: str | None = None,
    horse_ref: str | None = None,
    professional_ref: str | None = None,
    cycle_ref: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Paged visits; exact filters plus a scheduled-date window."""
    extra: tuple[list[str], list[object]] | None = (
        (["v.cycle_id = (SELECT id FROM shoeing_cycles WHERE ref = ?)"], [cycle_ref.strip()])
        if cycle_ref is not None
        else None
    )
    return fc.listing(
        store,
        alias="v",
        from_where=_FROM,
        select=_SELECT,
        view=visit_view,
        page=page,
        sort=sort,
        sorts=_SORTS,
        choices=(("v.status", status, VISIT_STATUSES), ("v.work_kind", work_kind, WORK_KINDS)),
        refs=(("h.ref", horse_ref, "horse ref"), ("p.ref", professional_ref, "professional ref")),
        window=("v.scheduled_on", from_on, to_on),
        extra=extra,
    )
