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


def define_shift(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    starts_time: str,
    ends_time: str,
    break_min: int,
    overnight: bool,
) -> dict[str, object]:
    """Create or redefine a shift by code, validating the window."""
    who = require_actor(actor)
    clean_code, values, minutes = _validate(code, name, starts_time, ends_time, break_min, overnight)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        existing = conn.execute("SELECT id FROM shifts WHERE code = ?", (clean_code,)).fetchone()
        if existing is None:
            conn.execute(
                "INSERT INTO shifts (code, name, starts_time, ends_time, break_min,"
                " overnight, status, created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
                (clean_code, *values, stamp, who, stamp, who),
            )
            action = "shift.define"
        else:
            conn.execute(
                "UPDATE shifts SET name = ?, starts_time = ?, ends_time = ?,"
                " break_min = ?, overnight = ?, updated_at = ?, updated_by = ?"
                " WHERE code = ?",
                (*values, stamp, who, clean_code),
            )
            action = "shift.redefine"
        audit(conn, who, action, clean_code, {"minutes": minutes}, stamp)
        row = fetch_shift(conn, clean_code)
    return shift_view(row)


def get_shift(store: Store, code: str) -> dict[str, object]:
    with store.transaction() as conn:
        return shift_view(fetch_shift(conn, code))


_SORTS = {"code": "code", "name": "name", "starts_time": "starts_time", "status": "status"}


def list_shifts(
    store: Store, *, page: Page, sort: str = "code", status: str | None = None
) -> dict[str, object]:
    """Paged shifts; optional exact status filter, allow-list sort."""
    where = ""
    params: tuple[object, ...] = ()
    if status is not None:
        where = " WHERE status = ?"
        params = (require_choice(status, "status", SHIFT_STATUSES),)
    rows = paged(
        store,
        select="SELECT *",
        from_where=f"shifts{where}",
        params=params,
        order="id",
        page=page,
        sort=sort,
        sorts=_SORTS,
    )
    return page_of([shift_view(row) for row in rows], total(store, f"shifts{where}", params), page)


def set_shift_status(store: Store, *, actor: str, code: str, status: str) -> dict[str, object]:
    """Activate/deactivate a shift; inactive shifts take no assignments."""
    who = require_actor(actor)
    target = require_choice(status, "status", SHIFT_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = fetch_shift(conn, code)
        if str(row["status"]) == target:
            from hoofline.errors import ConflictError

            raise ConflictError(f"shift is already {target}", detail=str(row["code"]))
        conn.execute(
            "UPDATE shifts SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, stamp, who, row["id"]),
        )
        audit(conn, who, f"shift.{target}", str(row["code"]), {}, stamp)
        updated = fetch_shift(conn, str(row["code"]))
    return shift_view(updated)
