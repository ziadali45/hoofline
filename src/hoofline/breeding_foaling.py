"""Foalings: outcome, foal count, and assistance per mare.

A foaling may link the completed covering that caused it (one
per covering, gestation 300-400 days for a carried foal) or
stand alone. Twins are ``foal_count`` 2; ``mixed`` is one live,
one not. Complications are mandatory unless live with at most
assisted help. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3

from hoofline.breeding_common import (
    GESTATION_MAX_DAYS,
    GESTATION_MIN_DAYS,
    Page,
    audit,
    check_breeding_age,
    choice_filters,
    days_between,
    fetch_horse,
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
    utc_now_iso,
    view_of,
    where_of,
)
from hoofline.errors import ConflictError, ValidationError
from hoofline.schema.breeding_migrations import ASSISTANCE_KINDS, FOALING_OUTCOMES
from hoofline.store import Store
from hoofline.validation import (
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

_SELECT = ("SELECT f.*, c.ref AS covering_ref, c.covering_on AS covering_on, "
           + labelled("m", "mare")
           + ", (SELECT COUNT(*) FROM foal_registrations r"
           " WHERE r.foaling_id = f.id"
           " AND r.status IN ('pending', 'registered')) AS registered_count"
           " FROM foalings f LEFT JOIN coverings c ON c.id = f.covering_id"
           + join_horse("m", "f.mare_id"))
