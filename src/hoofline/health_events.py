"""Per-horse health events (migration 42).

Illness, injury, treatment, and observation entries with severity
1-5, optionally linked to the visit that found them. Events are
append-only history: there is no update or delete, a correction is
a new event.
"""

from __future__ import annotations

from hoofline.errors import ValidationError
from hoofline.health_common import (
    EVENT_KINDS,
    audit,
    meta_view,
    paged,
    row_by_ref,
    stamp,
)
from hoofline.health_common import horse_id as _horse_id
from hoofline.records import Page
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int, require_text


def event_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "horse_id": int(str(row["horse_id"])),
        "visit_id": row["visit_id"],
        "at": str(row["at"]),
        "kind": str(row["kind"]),
        "detail": str(row["detail"]),
        "severity": int(str(row["severity"])),
        **meta_view(row),
    }
