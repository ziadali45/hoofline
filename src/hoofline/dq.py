"""Data-quality issue lifecycle (migration 83, ``DQI-`` refs).

``run_dq`` persists findings as issues keyed by
``check|entity_type|entity_id``: a repeat finding bumps
``seen_count``/``last_seen_at`` instead of duplicating, and a
resolved/wontfix issue that reappears reopens (audited). Issues
move ``open -> acknowledged -> resolved|wontfix`` with actor and
note; data itself is never auto-fixed.
"""

from __future__ import annotations

from hoofline.access_common import meta_view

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
