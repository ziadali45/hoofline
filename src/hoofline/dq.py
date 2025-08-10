"""Data-quality issue lifecycle (migration 83, ``DQI-`` refs).

``run_dq`` persists findings as issues keyed by
``check|entity_type|entity_id``: a repeat finding bumps
``seen_count``/``last_seen_at`` instead of duplicating, and a
resolved/wontfix issue that reappears reopens (audited). Issues
move ``open -> acknowledged -> resolved|wontfix`` with actor and
note; data itself is never auto-fixed.
"""

from __future__ import annotations

from hoofline.access_common import audit, meta_view
from hoofline.dq_checks import run_checks
from hoofline.records import new_reference, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor

ISSUE_STATUSES = ("open", "acknowledged", "resolved", "wontfix")
ISSUE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("acknowledged", "resolved", "wontfix"),
    "acknowledged": ("resolved", "wontfix"),
    "resolved": (),
    "wontfix": (),
}


def issue_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "check_code": str(row["check_code"]),
        "entity_type": str(row["entity_type"]),
        "entity_id": str(row["entity_id"]),
        "detail": str(row["detail"]),
        "severity": str(row["severity"]),
        "status": str(row["status"]),
        "first_seen_at": str(row["first_seen_at"]),
        "last_seen_at": str(row["last_seen_at"]),
        "seen_count": int(str(row["seen_count"])),
        "resolution_note": row["resolution_note"],
        "resolved_by": row["resolved_by"],
        "resolved_at": row["resolved_at"],
        **meta_view(row),
    }


def run_dq(store: Store, *, actor: str, today: str) -> dict[str, object]:
    """Run every check and upsert issues; returns per-check counts."""
    who, stamp = require_actor(actor), utc_now_iso()
    findings = run_checks(store, today=today)
    created = updated = reopened = 0
    with store.transaction() as conn:
        for check_code, items in findings.items():
            for entity_type, entity_id, detail, severity in items:
                key = f"{check_code}|{entity_type}|{entity_id}"
                row = conn.execute(
                    "SELECT * FROM data_quality_issues WHERE dedupe_key = ?", (key,)
                ).fetchone()
                if row is None:
                    ref = new_reference("DQI")
                    conn.execute(
                        "INSERT INTO data_quality_issues (ref, check_code, entity_type,"
                        " entity_id, detail, severity, status, dedupe_key, first_seen_at,"
                        " last_seen_at, seen_count, created_at, created_by, updated_at,"
                        " updated_by) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, 1,"
                        " ?, ?, ?, ?)",
                        (ref, check_code, entity_type, entity_id, detail, severity, key,
                         stamp, stamp, stamp, who, stamp, who),
                    )  # fmt: skip
                    created += 1
                    continue
                was_closed = str(row["status"]) in ("resolved", "wontfix")
                conn.execute(
                    "UPDATE data_quality_issues SET detail = ?, severity = ?,"
                    " status = CASE WHEN status IN ('resolved', 'wontfix')"
                    " THEN 'open' ELSE status END,"
                    " last_seen_at = ?, seen_count = seen_count + 1,"
                    " updated_at = ?, updated_by = ? WHERE id = ?",
                    (detail, severity, stamp, stamp, who, row["id"]),
                )
                reopened += 1 if was_closed else 0
                updated += 0 if was_closed else 1
        summary = {"created": created, "updated": updated, "reopened": reopened}
        audit(conn, who, "dq.run", "data_quality", "run", summary, stamp)
    counts = {code: len(items) for code, items in findings.items()}
    return {"today": today, "findings": counts, "total": sum(counts.values()), **summary}
