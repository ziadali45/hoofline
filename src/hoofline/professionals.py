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



def _clean_contact(
    practice: str | None, phone: str | None, email: str | None
) -> tuple[str | None, str | None, str | None]:
    return (
        optional_text(practice, "practice", max_length=120),
        require_phone(phone) if phone is not None else None,
        require_email(email) if email is not None else None,
    )


def _check_clash(
    conn: sqlite3.Connection,
    *,
    kind: str,
    name: str,
    practice: str | None,
    email: str | None,
    exclude_ref: str | None = None,
) -> None:
    """Duplicate email, or same kind+name+practice, is a conflict."""
    rows = conn.execute(
        "SELECT ref, kind, name, practice, email FROM professionals"
        " WHERE (? IS NOT NULL AND email = ?)"
        " OR (kind = ? AND name = ? AND practice IS ?)",
        (email, email, kind, name, practice),
    ).fetchall()
    for row in rows:
        if exclude_ref is not None and str(row[0]) == exclude_ref:
            continue
        field = "email" if email is not None and row[4] == email else "name and practice"
        raise ConflictError(
            f"professional with this {field} already exists", detail=str(row[0])
        )
