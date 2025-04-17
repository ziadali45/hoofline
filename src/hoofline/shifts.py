"""Shift definitions (migration 56): wall times, break, overnight.

A shift is defined by code and may be redefined; assignments
snapshot the window they were created from, so redefining a shift
only affects future assignments. Paid minutes are the gross window
minus the unpaid break, with overnight shifts wrapping past
midnight under an explicit flag. See ``docs/staff-rotas.md``.
"""

from __future__ import annotations

from hoofline.errors import ValidationError
from hoofline.records import Page, page_of, utc_now_iso
from hoofline.rota_common import (
    MAX_BREAK_MINUTES,
    audit,
    fetch_shift,
    paged,
    parse_time,
    shift_minutes,
    shift_view,
    total,
    type_code,
)
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_int, require_text

SHIFT_STATUSES = ("active", "inactive")


def _validate(
    code: str, name: str, starts_time: str, ends_time: str, break_min: int, overnight: bool
) -> tuple[str, tuple[object, ...], int]:
    """Clean shift fields plus paid minutes; rejects bad windows."""
    clean_code = type_code(code)
    starts = parse_time(starts_time, "starts_time")
    ends = parse_time(ends_time, "ends_time")
    clean_break = require_int(break_min, "break_min", minimum=0, maximum=MAX_BREAK_MINUTES)
    if not isinstance(overnight, bool):
        raise ValidationError("overnight must be a boolean", detail=repr(overnight))
    minutes = shift_minutes(starts, ends, clean_break, overnight)
    values: tuple[object, ...] = (
        require_text(name, "name", max_length=120),
        starts.strftime("%H:%M"),
        ends.strftime("%H:%M"),
        clean_break,
        int(overnight),
    )
    return clean_code, values, minutes
