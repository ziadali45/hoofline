"""Dental charts: draft, findings, finalize (next due), void."""

from __future__ import annotations

import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline.errors import ConflictError
from hoofline.schema.farrier_migrations import CHART_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_bool,
)

_FROM, _SELECT = fr.joined_select(
    "dental_charts",
    "d",
    ", (SELECT COUNT(*) FROM dental_findings f WHERE f.chart_id = d.id)"
    " AS finding_count,"
    " (SELECT COUNT(*) FROM dental_findings f WHERE f.chart_id = d.id"
    " AND f.status = 'open') AS open_finding_count,"
    " (SELECT COALESCE(SUM(amount_cents), 0) FROM care_costs k"
    " WHERE k.chart_id = d.id AND k.status = 'recorded') AS recorded_cost_cents",
)


def chart_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        **fc.label_fields(row, "horse"),
        **fc.label_fields(row, "professional"),
        "status": str(row["status"]),
        "charted_on": str(row["charted_on"]),
        "interval_days": int(str(row["interval_days"])),
        "next_due_on": row["next_due_on"],
        "sedation": bool(int(str(row["sedation"]))),
        "summary": row["summary"],
        "void_reason": row["void_reason"],
        "finding_count": int(str(row.get("finding_count") or 0)),
        "open_finding_count": int(str(row.get("open_finding_count") or 0)),
        "recorded_cost_cents": int(str(row.get("recorded_cost_cents") or 0)),
        **fc.meta(row),
    }


def fetch_chart(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined chart row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "dental chart", ref, _SELECT, "d")


def add_chart(
    store: Store,
    *,
    actor: str,
    horse_ref: str,
    professional_ref: str,
    charted_on: str,
    interval_days: int = 365,
    sedation: bool = False,
    summary: str | None = None,
) -> dict[str, object]:
    """Open a draft dental chart with an active dentist.

    One draft per horse; findings attach while draft, finalizing
    stamps the next due date from the interval.
    """
    who = require_actor(actor)
    day = parse_iso_date(charted_on, "charted_on")
    days = fr.interval(interval_days, "interval_days", 90, 730)
    sedated = require_bool(sedation, "sedation")
    clean = optional_text(summary, "summary", max_length=1000)
    stamp, ref = fc.utc_now_iso(), fc.new_reference("DEN")
    with store.transaction() as conn:
        horse = fr.check_horse(conn, horse_ref)
        pro = fr.check_pro(conn, professional_ref, "dentist")
        if fr.exists(
            conn,
            "SELECT COUNT(*) FROM dental_charts WHERE horse_id = ? AND status = 'draft'",
            (horse["id"],),
        ):
            raise ConflictError("horse already has a draft dental chart", detail=horse_ref)
        fr.create(
            conn,
            "dental_charts",
            {
                "ref": ref,
                "horse_id": horse["id"],
                "professional_id": pro["id"],
                "status": "draft",
                "charted_on": day,
                "interval_days": days,
                "sedation": int(sedated),
                "summary": clean,
            },
            who,
            stamp,
            "farrier.dental.add",
            ref,
            {
                "horse_ref": horse_ref,
                "professional_ref": professional_ref,
                "charted_on": day,
                "interval_days": days,
                "sedation": sedated,
            },
        )
        return chart_view(fetch_chart(conn, ref))


def finalize_chart(
    store: Store, *, actor: str, ref: str, summary: str | None = None
) -> dict[str, object]:
    """Draft to finalized; next due is charted_on plus the interval."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    clean = optional_text(summary, "summary", max_length=1000)
    with store.transaction() as conn:
        row = fetch_chart(conn, ref)
        due = fc.add_days(str(row["charted_on"]), int(str(row["interval_days"])))
        fields: dict[str, object] = {"next_due_on": due}
        if clean is not None:
            fields["summary"] = clean
        fr.move(
            conn,
            "dental chart",
            row,
            "finalized",
            fields,
            who,
            stamp,
            "farrier.dental.finalize",
            {"next_due_on": due},
        )
        return chart_view(fetch_chart(conn, ref))


def void_chart(store: Store, *, actor: str, ref: str, reason: str) -> dict[str, object]:
    """Void a draft/finalized chart with a reason; it leaves the sweep."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    clean = fr.required_note(reason, "voided dental chart")
    with store.transaction() as conn:
        row = fetch_chart(conn, ref)
        fr.move(
            conn,
            "dental chart",
            row,
            "voided",
            {"void_reason": clean, "next_due_on": None},
            who,
            stamp,
            "farrier.dental.void",
            {"reason": clean},
        )
        return chart_view(fetch_chart(conn, ref))


def get_chart(store: Store, ref: str) -> dict[str, object]:
    return fr.get_joined(store, "dental chart", ref, _SELECT, "d", chart_view)


_SORTS = {
    "ref": "d.ref",
    "status": "d.status",
    "charted_on": "d.charted_on",
    "next_due_on": "d.next_due_on",
}


def list_charts(
    store: Store,
    *,
    page: fc.Page,
    sort: str = "next_due_on",
    status: str | None = None,
    horse_ref: str | None = None,
    professional_ref: str | None = None,
    due_before: str | None = None,
) -> dict[str, object]:
    """Paged charts; exact filters, allow-list sort, bound params."""
    return fc.listing(
        store,
        alias="d",
        from_where=_FROM,
        select=_SELECT,
        view=chart_view,
        page=page,
        sort=sort,
        sorts=_SORTS,
        choices=(("d.status", status, CHART_STATUSES),),
        refs=(("h.ref", horse_ref, "horse ref"), ("p.ref", professional_ref, "professional ref")),
        before=("d.next_due_on", due_before, "due_before"),
    )
