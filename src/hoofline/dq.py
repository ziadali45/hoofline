"""Data-quality issue lifecycle (migration 83, ``DQI-`` refs).

``run_dq`` persists findings as issues keyed by
``check|entity_type|entity_id``: a repeat finding bumps
``seen_count``/``last_seen_at`` instead of duplicating, and a
resolved/wontfix issue that reappears reopens (audited). Issues
move ``open -> acknowledged -> resolved|wontfix`` with actor and
note; data itself is never auto-fixed.
"""

from __future__ import annotations

from hoofline.access_common import audit, check_transition, meta_view, paged
from hoofline.dq_checks import run_checks
from hoofline.errors import NotFoundError, ValidationError
from hoofline.records import Page, new_reference, utc_now_iso
from hoofline.store import Store
from hoofline.validation import optional_text, require_actor, require_choice, require_text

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
        summary: dict[str, object] = {"created": created, "updated": updated, "reopened": reopened}
        audit(conn, who, "dq.run", "data_quality", "run", summary, stamp)
    counts = {code: len(items) for code, items in findings.items()}
    return {"today": today, "findings": counts, "total": sum(counts.values()), **summary}


def get_issue(store: Store, ref: str) -> dict[str, object]:
    cleaned = require_text(ref, "issue ref", max_length=20)
    row = store.query_one("SELECT * FROM data_quality_issues WHERE ref = ?", (cleaned,))
    if row is None:
        raise NotFoundError("data quality issue not found", detail=cleaned)
    return issue_view(row)


def list_issues(
    store: Store, *, page: Page, sort: str = "id", status: str | None = None,
    check_code: str | None = None, severity: str | None = None,
) -> dict[str, object]:  # fmt: skip
    filters: list[tuple[str, object]] = []
    if status is not None:
        filters.append(("status", require_choice(status, "status", ISSUE_STATUSES)))
    if check_code is not None:
        filters.append(("check_code", require_text(check_code, "check code", max_length=60)))
    if severity is not None:
        filters.append(
            ("severity", require_choice(severity, "severity", ("low", "medium", "high")))
        )
    columns = {"id": "id", "severity": "severity", "last_seen_at": "last_seen_at"}
    return paged(store, table="data_quality_issues", filters=filters, sort=sort,
                 columns=columns, page=page, view=issue_view)  # fmt: skip


def transition_issue(
    store: Store, *, actor: str, ref: str, target: str, note: str | None = None
) -> dict[str, object]:
    who, stamp = require_actor(actor), utc_now_iso()
    clean_target = require_choice(target, "target status", ISSUE_STATUSES)
    clean_note = optional_text(note, "note")
    if clean_target in ("resolved", "wontfix") and clean_note is None:
        raise ValidationError("resolution note is required", detail=clean_target)
    with store.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM data_quality_issues WHERE ref = ?",
            (require_text(ref, "issue ref", max_length=20),),
        ).fetchone()
        if row is None:
            raise NotFoundError("data quality issue not found", detail=ref)
        check_transition(ISSUE_TRANSITIONS, "data quality issue", str(row["status"]), clean_target)
        closed = clean_target in ("resolved", "wontfix")
        conn.execute(
            "UPDATE data_quality_issues SET status = ?, resolution_note = ?,"
            " resolved_by = ?, resolved_at = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_target, clean_note, who if closed else None,
             stamp if closed else None, stamp, who, row["id"]),
        )  # fmt: skip
        audit(conn, who, f"dq.{clean_target}", "data_quality_issue", ref,
              {"note": clean_note}, stamp)  # fmt: skip
    return get_issue(store, ref)
