"""Shoeing cycles per horse: create, show, list, lifecycle."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.farrier_migrations import SHOE_KINDS
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
)

_FROM, _SELECT = fr.joined_select(
    "shoeing_cycles", "c",
    ", (SELECT COUNT(*) FROM farrier_visits v WHERE v.cycle_id = c.id"
    " AND v.status = 'scheduled') AS scheduled_visit_count,"
    " (SELECT COUNT(*) FROM farrier_visits v WHERE v.cycle_id = c.id"
    " AND v.status = 'completed') AS completed_visit_count")


def cycle_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        **fc.label_fields(row, "horse"), **fc.label_fields(row, "professional"),
        "shoe_kind": str(row["shoe_kind"]), "status": str(row["status"]),
        "interval_days": int(str(row["interval_days"])),
        "starts_on": str(row["starts_on"]), "last_shod_on": row["last_shod_on"],
        "next_due_on": str(row["next_due_on"]),
        "default_cost_cents": int(str(row["default_cost_cents"])),
        "note": row["note"], "end_reason": row["end_reason"],
        "scheduled_visit_count": int(str(row.get("scheduled_visit_count") or 0)),
        "completed_visit_count": int(str(row.get("completed_visit_count") or 0)),
        **fc.meta(row),
    }


def fetch_cycle(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined cycle row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "shoeing cycle", ref, _SELECT, "c")


def add_cycle(store: Store, *, actor: str, horse_ref: str, professional_ref: str,
              shoe_kind: str, interval_days: int, starts_on: str,
              next_due_on: str | None = None, default_cost_cents: int = 0,
              note: str | None = None) -> dict[str, object]:
    """Start a horse's live shoeing cycle with an active farrier.

    One live (active/paused) cycle per horse; the first due date
    defaults to starts_on plus the interval and must follow it.
    """
    who = require_actor(actor)
    kind = require_choice(shoe_kind, "shoe_kind", SHOE_KINDS)
    days = fr.interval(interval_days, "interval_days", 7, 120)
    starts = parse_iso_date(starts_on, "starts_on")
    due = parse_iso_date(next_due_on, "next_due_on") if next_due_on else fc.add_days(starts, days)
    if due <= starts:
        raise ValidationError("next_due_on must follow starts_on", detail=due)
    cost = require_money_cents(default_cost_cents, "default_cost_cents")
    clean_note = optional_text(note, "note", max_length=500)
    stamp, ref = fc.utc_now_iso(), fc.new_reference("SHC")
    with store.transaction() as conn:
        horse = fr.check_horse(conn, horse_ref)
        pro = fr.check_pro(conn, professional_ref, "farrier")
        live = fr.count(conn, "SELECT COUNT(*) FROM shoeing_cycles WHERE horse_id = ?"
                              " AND status IN ('active', 'paused')", (horse["id"],))
        if live:
            raise ConflictError("horse already has a live shoeing cycle",
                                detail=horse_ref)
        fr.insert(conn, "shoeing_cycles",
                  {"ref": ref, "horse_id": horse["id"], "professional_id": pro["id"],
                   "shoe_kind": kind, "status": "active", "interval_days": days,
                   "starts_on": starts, "next_due_on": due,
                   "default_cost_cents": cost, "note": clean_note}, who, stamp)
        fr.audit(conn, who, "farrier.cycle.add", ref,
                 {"horse_ref": horse_ref, "professional_ref": professional_ref,
                  "shoe_kind": kind, "interval_days": days, "next_due_on": due}, stamp)
        return cycle_view(fetch_cycle(conn, ref))
