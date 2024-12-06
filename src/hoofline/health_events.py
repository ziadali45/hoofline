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


def add_event(
    store: Store,
    *,
    actor: str,
    horse_id: int,
    kind: str,
    detail: str,
    severity: int,
    at: str | None = None,
    visit_ref: str | None = None,
) -> dict[str, object]:
    """Append one event; a linked visit must belong to the same horse."""
    who = require_actor(actor)
    horse = _horse_id(horse_id)
    clean_kind = require_choice(kind, "kind", EVENT_KINDS)
    clean_detail = require_text(detail, "detail", max_length=2000)
    clean_severity = require_int(severity, "severity", minimum=1, maximum=5)
    when = stamp(at)
    with store.transaction() as conn:
        visit_id: int | None = None
        if visit_ref is not None:
            visit = row_by_ref(conn, "visits", visit_ref, "visit")
            if int(str(visit["horse_id"])) != horse:
                raise ValidationError(
                    "visit belongs to a different horse", detail=visit_ref
                )
            visit_id = int(str(visit["id"]))
        cur = conn.execute(
            "INSERT INTO health_events (horse_id, visit_id, at, kind, detail,"
            " severity, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (horse, visit_id, when, clean_kind, clean_detail,
             clean_severity, when, who, when, who),
        )
        audit(conn, who, "health.event.add", "health_event", str(cur.lastrowid),
              {"horse_id": horse, "kind": clean_kind,
               "severity": clean_severity, "visit_id": visit_id}, when)
        row = dict(conn.execute(
            "SELECT * FROM health_events WHERE id = ?", (cur.lastrowid,)
        ).fetchone())
    return event_view(row)


def list_events(
    store: Store,
    *,
    page: Page,
    sort: str = "-at",
    horse_id: int | None = None,
    kind: str | None = None,
    min_severity: int | None = None,
) -> dict[str, object]:
    """Paged events; severity floor is explicit, never a hidden cut."""
    if min_severity is not None:
        require_int(min_severity, "min_severity", minimum=1, maximum=5)
    filters: list[tuple[str, object]] = []
    if horse_id is not None:
        filters.append(("horse_id", _horse_id(horse_id)))
    if kind is not None:
        filters.append(("kind", require_choice(kind, "kind", EVENT_KINDS)))
    columns = {"at": "at", "severity": "severity", "kind": "kind", "id": "id"}
    if min_severity is None:
        return paged(store, table="health_events", filters=filters, sort=sort,
                     columns=columns, page=page, view=event_view)
    from hoofline.records import page_of, require_sort
    from hoofline.health_common import total

    field, descending = require_sort(sort, tuple(columns))
    where = " AND ".join(f"{c} = ?" for c, _ in filters)
    clause = f" WHERE {where} AND severity >= ?" if where else " WHERE severity >= ?"
    params = tuple(v for _, v in filters) + (min_severity,)
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT * FROM health_events{clause}"
        f" ORDER BY {columns[field]} {direction}, id DESC LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    return page_of([event_view(r) for r in rows],
                   total(store, "health_events" + clause, params), page)
