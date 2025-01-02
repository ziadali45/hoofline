"""Staff members (migration 55): identity, role, rate, weekly cap.

A staff member is ``active`` or ``inactive``; only active staff take
new assignments or leave. The hourly rate is integer USD cents and
the weekly cap is hundredths of an hour, so 3750 means 37.5 hours.
Assignments snapshot both values, so edits here never rewrite a
published rota. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

from hoofline.records import Page, new_reference, page_of, utc_now_iso
from hoofline.rota_common import (
    MAX_WEEK_HOURS_X100,
    STAFF_ROLES,
    STAFF_STATUSES,
    STAFF_TRANSITIONS,
    audit,
    check_transition,
    fetch_ref,
    paged,
    staff_view,
    total,
)
from hoofline.store import Store
from hoofline.validation import (
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
    require_text,
)


def _validate(name: str, role: str, hourly_cents: int, max_hours: int) -> tuple[str, str, int, int]:
    return (
        require_text(name, "name", max_length=120),
        require_choice(role, "role", STAFF_ROLES),
        require_money_cents(hourly_cents, "hourly_cents"),
        require_int(max_hours, "max_hours_week_x100", minimum=1, maximum=MAX_WEEK_HOURS_X100),
    )


def add_staff(
    store: Store,
    *,
    actor: str,
    name: str,
    role: str,
    hourly_cents: int,
    max_hours_week_x100: int,
) -> dict[str, object]:
    """Create an active staff member with a fresh ``STF-`` reference."""
    who = require_actor(actor)
    clean = _validate(name, role, hourly_cents, max_hours_week_x100)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        ref = new_reference("STF")
        conn.execute(
            "INSERT INTO staff (ref, name, role, hourly_cents, max_hours_week_x100,"
            " status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (ref, *clean, stamp, who, stamp, who),
        )
        audit(conn, who, "staff.add", ref, {"name": clean[0], "role": clean[1]}, stamp)
        row = fetch_ref(conn, "staff", ref)
    return staff_view(row)


def get_staff(store: Store, ref: str) -> dict[str, object]:
    with store.transaction() as conn:
        return staff_view(fetch_ref(conn, "staff", ref))


_SORTS = {"ref": "ref", "name": "name", "role": "role", "status": "status"}


def list_staff(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    status: str | None = None,
    role: str | None = None,
) -> dict[str, object]:
    """Paged staff; optional exact status/role filters, allow-list sort."""
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", STAFF_STATUSES))
    if role is not None:
        clauses.append("role = ?")
        params.append(require_choice(role, "role", STAFF_ROLES))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = paged(
        store,
        select="SELECT *",
        from_where=f"staff{where}",
        params=tuple(params),
        order="id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    count = total(store, f"staff{where}", tuple(params))
    return page_of([staff_view(row) for row in rows], count, page)


def update_staff(
    store: Store,
    *,
    actor: str,
    ref: str,
    name: str,
    role: str,
    hourly_cents: int,
    max_hours_week_x100: int,
) -> dict[str, object]:
    """Replace editable fields; existing assignments keep snapshots."""
    who = require_actor(actor)
    clean = _validate(name, role, hourly_cents, max_hours_week_x100)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "staff", ref)
        conn.execute(
            "UPDATE staff SET name = ?, role = ?, hourly_cents = ?,"
            " max_hours_week_x100 = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (*clean, stamp, who, row["id"]),
        )
        audit(conn, who, "staff.update", str(row["ref"]), {"role": clean[1]}, stamp)
        updated = fetch_ref(conn, "staff", str(row["ref"]))
    return staff_view(updated)


def set_staff_status(store: Store, *, actor: str, ref: str, status: str) -> dict[str, object]:
    """Move active <-> inactive; planned assignments are left as-is."""
    who = require_actor(actor)
    target = require_choice(status, "status", STAFF_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_ref(conn, "staff", ref)
        check_transition(STAFF_TRANSITIONS, "staff", str(row["status"]), target)
        conn.execute(
            "UPDATE staff SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, stamp, who, row["id"]),
        )
        audit(conn, who, f"staff.{target}", str(row["ref"]), {}, stamp)
        updated = fetch_ref(conn, "staff", str(row["ref"]))
    return staff_view(updated)
