"""Arena bookings: public facade over the arena modules.

Implementation lives in :mod:`hoofline.arenas`,
:mod:`hoofline.arena_bookings`, :mod:`hoofline.arena_blocks`,
:mod:`hoofline.arena_series`, and :mod:`hoofline.arena_report`;
see ``docs/arena.md``.
"""

from __future__ import annotations

from hoofline.arena_blocks import add_block, cancel_block, get_block, list_blocks
from hoofline.arena_bookings import (
    book_arena,
    cancel_booking,
    complete_booking,
    confirm_booking,
    get_booking,
    sweep_holds,
)
from hoofline.arena_common import (
    ARENA_STATUSES,
    ARENA_SURFACES,
    ARENA_TRANSITIONS,
    BLOCK_KINDS,
    BLOCK_STATUSES,
    BLOCK_TRANSITIONS,
    BOOKING_PURPOSES,
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    HOLD_HOURS,
    SERIES_STATUSES,
    SERIES_TRANSITIONS,
)
from hoofline.arena_report import arena_health, arena_metrics, list_bookings, timetable
from hoofline.arena_series import cancel_series, create_series, get_series, list_series
from hoofline.arenas import (
    add_arena,
    get_arena,
    list_arena_rates,
    list_arenas,
    set_arena_rate,
    set_arena_status,
)

# Facade: every imported name above is the public surface.
__all__ = sorted(name for name in globals() if not name.startswith("_"))
