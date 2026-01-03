"""Coverings: book a mare to a stallion, complete, or cancel.

Booking requires active profiles covering the date, both horses
at least three years old, the mare not confirmed in foal, no
other live booking for her, and room under the stallion's
season cap. The fee snapshots the stud fee unless given
explicitly. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.breeding_common import (
    COVERING_TRANSITIONS,
    Page,
    audit,
    check_breeding_age,
    check_transition,
    choice_filters,
    expected_foaling_on,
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
    ref_filter,
    require_active_profile,
    update_row,
    utc_now_iso,
    where_of,
)
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.breeding_migrations import COVERING_METHODS, COVERING_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
    require_text,
)

_SELECT = ("SELECT c.*, " + labelled("m", "mare") + ", " + labelled("s", "stallion")
           + " FROM coverings c" + join_horse("m", "c.mare_id")
           + join_horse("s", "c.stallion_id"))
_FROM = ("coverings c" + join_horse("m", "c.mare_id")
         + join_horse("s", "c.stallion_id"))
