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

