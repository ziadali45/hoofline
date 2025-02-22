"""Staff rotas: public facade over the rota modules.

Implementation lives in :mod:`hoofline.staff`, :mod:`hoofline.shifts`,
:mod:`hoofline.rota_assignments`, :mod:`hoofline.time_entries`,
:mod:`hoofline.leave`, and :mod:`hoofline.rota_report`; shared
helpers and state machines are in :mod:`hoofline.rota_common`.
See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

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
from hoofline.leave import decide_leave, get_leave, list_leave, request_leave
from hoofline.rota_assignments import (
    assign_staff,
    get_assignment,
    list_assignments,
    rota_week,
)
from hoofline.rota_changes import mark_absent, swap_assignment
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

__all__ = [
    "ASSIGNMENT_STATUSES",
    "ASSIGNMENT_TRANSITIONS",
    "ENTRY_STATUSES",
    "LEAVE_KINDS",
    "LEAVE_STATUSES",
    "LEAVE_TRANSITIONS",
    "REST_MINUTES",
    "SHIFT_STATUSES",
    "STAFF_ROLES",
    "STAFF_STATUSES",
    "STAFF_TRANSITIONS",
    "add_staff",
    "assign_staff",
    "decide_leave",
    "define_shift",
    "get_assignment",
    "get_leave",
    "get_shift",
    "get_staff",
    "list_assignments",
    "list_leave",
    "list_shifts",
    "list_staff",
    "mark_absent",
    "request_leave",
    "rota_week",
    "set_shift_status",
    "set_staff_status",
    "swap_assignment",
    "update_staff",
]
