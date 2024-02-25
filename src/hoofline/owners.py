"""Owners service: yard clients, person or business.

An owner is the billing and contact party for horses and contracts.
Email is normalized lower case and unique across owners when present;
phone is E.164-ish. Business owners must carry a legal name, person
owners must not. Status moves only along ``TRANSITIONS``; archived is
terminal and rejects every later mutation. Every write names its
actor, runs in one ``BEGIN IMMEDIATE`` transaction, binds parameters,
and appends its audit entry in that same transaction.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, new_reference, page_of, require_sort, utc_now_iso
from hoofline.store import Store, append_audit
from hoofline.validation import (
    MAX_NAME,
    optional_text,
    require_actor,
    require_choice,
    require_email,
    require_phone,
    require_text,
)

KINDS = ("person", "business")
STATUSES = ("prospect", "active", "suspended", "archived")
ADD_STATUSES = ("prospect", "active")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "prospect": ("active",),
    "active": ("suspended", "archived"),
    "suspended": ("active", "archived"),
    "archived": (),
}
SORTS = ("display_name", "created_at", "ref", "status")
_SORT_COLUMNS = {name: name for name in SORTS}
_COLUMNS = (
    "id, ref, kind, display_name, legal_name, email, phone, status, "
    "created_at, created_by, updated_at, updated_by"
)


def _validate_kind_legal(kind: str, legal_name: str | None) -> tuple[str, str | None]:
    """Business requires legal_name; person must not set it. No ignoring."""
    cleaned_kind = require_choice(kind, "kind", KINDS)
    cleaned_legal = optional_text(legal_name, "legal name", max_length=MAX_NAME)
    if cleaned_kind == "business" and cleaned_legal is None:
        raise ValidationError("business owner requires legal name")
    if cleaned_kind == "person" and cleaned_legal is not None:
        raise ValidationError("person owner must not set legal name", detail=cleaned_legal)
    return cleaned_kind, cleaned_legal
