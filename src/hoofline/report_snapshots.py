"""Saved report snapshots (migration 82, ``RPT-`` refs): one frozen
KPI payload with numerator/denominator/bp, reprintable exactly.
Immutable — saving again creates a new ref, never edits history."""

from __future__ import annotations

import json

from hoofline.access_common import audit, meta_view, paged
from hoofline.errors import NotFoundError
from hoofline.records import Page, new_reference, utc_now_iso
from hoofline.report_common import inclusive_period as period
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_text

_KINDS = ("occupancy", "revenue", "arrears", "lessons", "feed_cost", "health", "staff")


def snapshot_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "kind": str(row["kind"]),
        "period_start": str(row["period_start"]),
        "period_end": str(row["period_end"]),
        "numerator": int(str(row["numerator"])),
        "denominator": int(str(row["denominator"])),
        "value_bp": int(str(row["value_bp"])) if row["value_bp"] is not None else None,
        "payload": json.loads(str(row["payload_json"])),
        **meta_view(row),
    }


def save_snapshot(
    store: Store, *, actor: str, payload: dict[str, object], start: str, end: str
) -> dict[str, object]:
    who = require_actor(actor)
    kind = require_choice(str(payload.get("kind", "")), "report kind", _KINDS)
    period(start, end)
    ref, stamp = new_reference("RPT"), utc_now_iso()
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO report_snapshots (ref, kind, period_start, period_end,"
            " numerator, denominator, value_bp, payload_json,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ref, kind, start, end, payload["numerator"], payload["denominator"],
                payload.get("value_bp"), json.dumps(payload, sort_keys=True),
                stamp, who, stamp, who,
            ),
        )  # fmt: skip
        audit(conn, who, "report.snapshot", "report_snapshot", ref, {"kind": kind}, stamp)
        row = conn.execute("SELECT * FROM report_snapshots WHERE ref = ?", (ref,)).fetchone()
    return snapshot_view(dict(row)) if row else {}


def get_snapshot(store: Store, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "snapshot ref", max_length=20)
    row = store.query_one("SELECT * FROM report_snapshots WHERE ref = ?", (cleaned,))
    if row is None:
        raise NotFoundError("report snapshot not found", detail=cleaned)
    return snapshot_view(row)


def list_snapshots(
    store: Store, *, page: Page, sort: str = "created_at", kind: str | None = None
) -> dict[str, object]:
    filters: list[tuple[str, object]] = []
    if kind is not None:
        filters.append(("kind", require_choice(kind, "report kind", _KINDS)))
    columns = {"created_at": "created_at", "kind": "kind", "period_start": "period_start"}
    return paged(
        store, table="report_snapshots", filters=filters, sort=sort,
        columns=columns, page=page, view=snapshot_view,
    )  # fmt: skip
