"""Professionals: farriers, vets, dentists, physios (migration 40).

A professional is ``active`` until ``archived`` (soft state, never
deleted); archived professionals take no new visits. Email, when
given, is normalized and unique; phone is E.164-ish or rejected.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError
from hoofline.health_common import (
    PRO_KINDS,
    PRO_STATUSES,
    PRO_TRANSITIONS,
    audit,
    check_transition,
    meta_view,
    paged,
    row_by_ref,
)
from hoofline.records import Page, new_reference, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_email,
    require_phone,
    require_text,
)


def pro_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "kind": str(row["kind"]),
        "name": str(row["name"]),
        "practice": row["practice"],
        "phone": row["phone"],
        "email": row["email"],
        "status": str(row["status"]),
        **meta_view(row),
    }

