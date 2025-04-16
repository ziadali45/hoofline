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
