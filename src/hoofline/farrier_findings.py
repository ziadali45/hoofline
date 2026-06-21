"""Dental findings per tooth on a draft chart; resolve when treated."""

from __future__ import annotations

import re
import sqlite3

from hoofline import facility_common as fc
from hoofline import farrier_common as fr
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.farrier_migrations import (
    FINDING_ACTIONS,
    FINDING_KINDS,
    FINDING_STATUSES,
    SEVERITIES,
)
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
)

_FROM = (
    "dental_findings f JOIN dental_charts d ON d.id = f.chart_id JOIN horses h ON h.id = d.horse_id"
)
_SELECT = "SELECT f.*, d.ref AS chart_ref, h.ref AS horse_ref, h.name AS horse_name FROM " + _FROM
_TOOTH = re.compile(r"^[1-8](0[1-9]|1[01])$")


def finding_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "chart_ref": row.get("chart_ref"),
        **fc.label_fields(row, "horse"),
        "tooth": str(row["tooth"]),
        "kind": str(row["kind"]),
        "severity": str(row["severity"]),
        "action": str(row["action"]),
        "status": str(row["status"]),
        "resolved_on": row["resolved_on"],
        "note": row["note"],
        **fc.meta(row),
    }


def fetch_finding(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Joined finding row by ref; NotFoundError when absent."""
    return fr.fetch_joined(conn, "dental finding", ref, _SELECT, "f")


def clean_tooth(value: str) -> str:
    """A Triadan tooth code: quadrant 1-8, tooth 01-11."""
    tooth = value.strip() if isinstance(value, str) else ""
    if not _TOOTH.match(tooth):
        raise ValidationError("tooth must be a Triadan code like 106", detail=tooth)
    return tooth


def add_finding(
    store: Store,
    *,
    actor: str,
    chart_ref: str,
    tooth: str,
    kind: str,
    severity: str,
    action: str,
    note: str | None = None,
) -> dict[str, object]:
    """Chart one finding; only a draft chart takes new findings."""
    who = require_actor(actor)
    clean_tooth_code = clean_tooth(tooth)
    clean_kind = require_choice(kind, "kind", FINDING_KINDS)
    clean_severity = require_choice(severity, "severity", SEVERITIES)
    clean_action = require_choice(action, "action", FINDING_ACTIONS)
    clean_note = optional_text(note, "note", max_length=500)
    stamp, ref = fc.utc_now_iso(), fc.new_reference("DFD")
    with store.transaction() as conn:
        chart = fr.fetch_ref(conn, "dental chart", chart_ref)
        fr.require_status(chart, "dental chart", "draft")
        if fr.exists(
            conn,
            "SELECT COUNT(*) FROM dental_findings WHERE chart_id = ? AND tooth = ? AND kind = ?",
            (chart["id"], clean_tooth_code, clean_kind),
        ):
            raise ConflictError(
                "tooth already charted with this finding kind", detail=clean_tooth_code
            )
        fr.create(
            conn,
            "dental_findings",
            {
                "ref": ref,
                "chart_id": chart["id"],
                "tooth": clean_tooth_code,
                "kind": clean_kind,
                "severity": clean_severity,
                "action": clean_action,
                "status": "open",
                "note": clean_note,
            },
            who,
            stamp,
            "farrier.dental.finding.add",
            ref,
            {
                "chart_ref": chart_ref,
                "tooth": clean_tooth_code,
                "kind": clean_kind,
                "severity": clean_severity,
                "action": clean_action,
            },
        )
        return finding_view(fetch_finding(conn, ref))


def resolve_finding(store: Store, *, actor: str, ref: str, resolved_on: str) -> dict[str, object]:
    """Open to resolved on a date not before the chart date."""
    who, stamp = require_actor(actor), fc.utc_now_iso()
    day = parse_iso_date(resolved_on, "resolved_on")
    with store.transaction() as conn:
        row = fetch_finding(conn, ref)
        chart = fr.fetch_ref(conn, "dental chart", str(row["chart_ref"]))
        if day < str(chart["charted_on"]):
            raise ValidationError("resolved_on must not precede charted_on", detail=day)
        fr.move(
            conn,
            "dental finding",
            row,
            "resolved",
            {"resolved_on": day},
            who,
            stamp,
            "farrier.dental.finding.resolve",
            {"resolved_on": day},
        )
        return finding_view(fetch_finding(conn, ref))


def get_finding(store: Store, ref: str) -> dict[str, object]:
    return fr.get_joined(store, "dental finding", ref, _SELECT, "f", finding_view)


_SORTS = {
    "ref": "f.ref",
    "tooth": "f.tooth",
    "severity": "f.severity",
    "status": "f.status",
    "kind": "f.kind",
}


def list_findings(
    store: Store,
    *,
    page: fc.Page,
    sort: str = "tooth",
    status: str | None = None,
    kind: str | None = None,
    severity: str | None = None,
    chart_ref: str | None = None,
    horse_ref: str | None = None,
) -> dict[str, object]:
    """Paged findings; exact filters, allow-list sort, bound params."""
    return fc.listing(
        store,
        alias="f",
        from_where=_FROM,
        select=_SELECT,
        view=finding_view,
        page=page,
        sort=sort,
        sorts=_SORTS,
        choices=(
            ("f.status", status, FINDING_STATUSES),
            ("f.kind", kind, FINDING_KINDS),
            ("f.severity", severity, SEVERITIES),
        ),
        refs=(("d.ref", chart_ref, "chart ref"), ("h.ref", horse_ref, "horse ref")),
    )
