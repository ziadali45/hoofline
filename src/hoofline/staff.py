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
