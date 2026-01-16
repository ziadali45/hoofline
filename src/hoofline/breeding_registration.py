"""Foal registration: create the foal's horse record and register it.

Registering a live foal creates its horse record (colt ->
stallion, filly -> mare, born on the foaling date) and a pending
registration naming dam, sire, and registry, in one transaction.
Capacity is the live-foal count: twins register twice, a
stillborn never. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.breeding_common import (
    REGISTRATION_TRANSITIONS,
    Page,
    audit,
    check_transition,
    choice_filters,
    fetch_ref,
    get_joined,
    join_horse,
    label_fields,
    labelled,
    live_foals,
    meta,
    new_reference,
    note_rule,
    paged_view,
    ref_filter,
    update_row,
    utc_now_iso,
    view_of,
    where_of,
)
from hoofline.errors import ConflictError
from hoofline.horses import validate_identity
from hoofline.schema.breeding_migrations import FOAL_SEXES, REGISTRATION_STATUSES
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_money_cents,
    require_text,
)

_SELECT = ("SELECT r.*, f.ref AS foaling_ref, " + labelled("h", "horse")
           + ", " + labelled("d", "dam")
           + ", s.ref AS sire_ref, s.name AS sire_name"
           " FROM foal_registrations r"
           " JOIN foalings f ON f.id = r.foaling_id"
           + join_horse("h", "r.horse_id") + join_horse("d", "r.dam_id")
           + " LEFT JOIN horses s ON s.id = r.sire_id")
