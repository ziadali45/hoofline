"""Breeding profiles: enrol mares/stallions, status, fee, window.

One profile per horse, role pinned to the horse's sex (geldings
cannot enrol). Only stallions carry a stud fee (USD cents) and a
per-season covering cap. Resting/retired profiles require a note
and take no new coverings; retiring is refused while a booked
covering still involves the horse. See ``docs/breeding.md``.
"""

from __future__ import annotations

from hoofline.breeding_common import (
    PROFILE_TRANSITIONS,
    Page,
    audit,
    check_horse_breedable,
    check_transition,
    choice_filters,
    fetch_horse,
    fetch_joined,
    fetch_ref,
    get_joined,
    join_horse,
    label_fields,
    labelled,
    meta,
    new_reference,
    note_rule,
    paged_view,
    profile_for_horse,
    ref_filter,
    update_row,
    utc_now_iso,
    where_of,
)
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.breeding_migrations import PROFILE_ROLES, PROFILE_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_money_cents,
)

_SELECT = ("SELECT p.*, " + labelled("h", "horse")
           + " FROM breeding_profiles p" + join_horse("h", "p.horse_id"))



def profile_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]),
        **label_fields(row, "horse"), "role": str(row["role"]),
        "status": str(row["status"]),
        "stud_fee_cents": int(str(row["stud_fee_cents"])),
        "season_cap": row["season_cap"],
        "available_from": row["available_from"],
        "available_to": row["available_to"],
        "status_note": row["status_note"], **meta(row),
    }


def _window(available_from: str | None,
            available_to: str | None) -> tuple[str | None, str | None]:
    """Validated availability window; end must not precede start."""
    start = parse_iso_date(available_from, "available_from") \
        if available_from is not None else None
    end = parse_iso_date(available_to, "available_to") \
        if available_to is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError("available_to must not precede available_from",
                              detail=end)
    return start, end


def _stallion_terms(role: str, stud_fee_cents: int,
                    season_cap: int | None) -> tuple[int, int | None]:
    """Fee/cap are stallion-only; a mare carrying either refuses."""
    fee = require_money_cents(stud_fee_cents, "stud_fee_cents")
    cap = None if season_cap is None else require_int(
        season_cap, "season_cap", minimum=1, maximum=500)
    if role == "mare" and (fee or cap is not None):
        raise ConflictError("mares carry no stud fee or season cap")
    return fee, cap
