"""Staff rotas: public facade over the rota modules.

Implementation lives in :mod:`hoofline.staff`, :mod:`hoofline.shifts`,
:mod:`hoofline.rota_assignments`, :mod:`hoofline.time_entries`,
:mod:`hoofline.leave`, and :mod:`hoofline.rota_report`; shared
helpers and state machines are in :mod:`hoofline.rota_common`.
See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

from hoofline.leave import decide_leave, get_leave, list_leave, request_leave
from hoofline.rota_assignments import (
    assign_staff,
    get_assignment,
    list_assignments,
    rota_week,
)
from hoofline.rota_changes import mark_absent, swap_assignment
from hoofline.rota_common import (
    ASSIGNMENT_STATUSES,
    ASSIGNMENT_TRANSITIONS,
    ENTRY_STATUSES,
    LEAVE_KINDS,
    LEAVE_STATUSES,
    LEAVE_TRANSITIONS,
    REST_MINUTES,
    STAFF_ROLES,
    STAFF_STATUSES,
    STAFF_TRANSITIONS,
)
from hoofline.rota_report import rota_health, rota_metrics, rota_tables_present, staff_pay
from hoofline.shifts import (
    SHIFT_STATUSES,
    define_shift,
    get_shift,
    list_shifts,
    set_shift_status,
)
from hoofline.staff import (
    add_staff,
    get_staff,
    list_staff,
    set_staff_status,
    update_staff,
)
from hoofline.time_entries import (
    approve_entry,
    clock_in,
    clock_out,
    get_entry,
    list_entries,
)

# Facade: every imported name above is the public surface.
__all__ = sorted(name for name in globals() if not name.startswith("_"))
