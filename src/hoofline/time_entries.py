"""Time entries (migration 58): clock in/out and approval.

One entry per assignment. Clock timestamps are UTC ISO at whole
minute precision. Clocking out moves the assignment to ``worked``;
approval fixes ``approved_minutes`` (elapsed minus the assignment's
break snapshot unless the approver records fewer) and is the only
basis for pay: ``round_half_up(approved_minutes * hourly / 60)``
per entry, in USD cents. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

from hoofline.errors import ConflictError, ValidationError
from hoofline.records import Page, page_of, utc_now_iso
from hoofline.rota_common import (
    ASSIGNMENT_TRANSITIONS,
    ENTRY_FROM,
    ENTRY_SELECT,
    ENTRY_STATUSES,
    audit,
    check_transition,
    entry_view,
    fetch_assignment,
    fetch_entry,
    paged,
    parse_clock,
    total,
)
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int

MAX_ENTRY_MINUTES = 24 * 60
