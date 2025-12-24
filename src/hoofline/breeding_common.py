"""Shared helpers for breeding & foaling (migrations 110-114).

Money is integer USD cents; dates are yard-local ``YYYY-MM-DD``
and timestamps UTC ISO with ``Z``. Every mutation runs in a
``BEGIN IMMEDIATE`` transaction (``Store.transaction``) with its
audit entry in the same commit, and names its actor. Generic
paging/note/date helpers are reused from
:mod:`hoofline.facility_common` rather than copied; enum tuples
live in the migration module so DDL CHECKs and validation can
never drift. See ``docs/breeding.md``.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.errors import ConflictError
from hoofline.facility_common import add_days, days_between, label_fields, note_rule
from hoofline.facility_common import paged_view, parse_today, ref_filter, update_row
from hoofline.records import Page, check_transition, choice_filters, fetch_by_ref
from hoofline.records import new_reference, utc_now_iso, where_of
from hoofline.records import meta_view as meta
from hoofline.store import domain_audit

__all__ = [
    "Page", "add_days", "check_transition", "choice_filters", "days_between",
    "label_fields", "meta", "new_reference", "note_rule", "paged_view",
    "parse_today", "ref_filter", "update_row", "utc_now_iso", "where_of",
]
