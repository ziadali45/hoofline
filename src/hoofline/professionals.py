"""Professionals: farriers, vets, dentists, physios (migration 40).

A professional is ``active`` until ``archived`` (soft state, never
deleted); archived professionals take no new visits. Email, when
given, is normalized and unique; phone is E.164-ish or rejected.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, ValidationError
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
        raise ConflictError(f"professional with this {field} already exists", detail=str(row[0]))


def add_professional(
    store: Store,
    *,
    actor: str,
    kind: str,
    name: str,
    practice: str | None = None,
    phone: str | None = None,
    email: str | None = None,
) -> dict[str, object]:
    """Create an active professional with a fresh ``PRO-`` reference."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", PRO_KINDS)
    clean_name = require_text(name, "name", max_length=120)
    clean_practice, clean_phone, clean_email = _clean_contact(practice, phone, email)
    at = utc_now_iso()
    with store.transaction() as conn:
        _check_clash(
            conn,
            kind=clean_kind,
            name=clean_name,
            practice=clean_practice,
            email=clean_email,
        )
        ref = new_reference("PRO")
        conn.execute(
            "INSERT INTO professionals (ref, kind, name, practice, phone, email,"
            " status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (
                ref,
                clean_kind,
                clean_name,
                clean_practice,
                clean_phone,
                clean_email,
                at,
                who,
                at,
                who,
            ),
        )
        audit(
            conn,
            who,
            "professional.add",
            "professional",
            ref,
            {"kind": clean_kind, "name": clean_name},
            at,
        )
        row = row_by_ref(conn, "professionals", ref, "professional")
    return pro_view(row)


def get_professional(store: Store, ref: str) -> dict[str, object]:
    return pro_view(row_by_ref(store.conn, "professionals", ref, "professional"))


def list_professionals(
    store: Store,
    *,
    page: Page,
    sort: str = "name",
    kind: str | None = None,
    status: str | None = None,
) -> dict[str, object]:
    filters: list[tuple[str, object]] = []
    if kind is not None:
        filters.append(("kind", require_choice(kind, "kind", PRO_KINDS)))
    if status is not None:
        filters.append(("status", require_choice(status, "status", PRO_STATUSES)))
    columns = {"name": "name", "kind": "kind", "status": "status", "id": "id"}
    return paged(
        store,
        table="professionals",
        filters=filters,
        sort=sort,
        columns=columns,
        page=page,
        view=pro_view,
    )


def archive_professional(store: Store, *, actor: str, ref: str) -> dict[str, object]:
    """Archive a professional; open visits block it (no silent orphan)."""
    who, at = require_actor(actor), utc_now_iso()
    with store.transaction() as conn:
        row = row_by_ref(conn, "professionals", ref, "professional")
        check_transition(PRO_TRANSITIONS, "professional", str(row["status"]), "archived")
        open_visits = conn.execute(
            "SELECT COUNT(*) FROM visits WHERE professional_id = ?"
            " AND status IN ('scheduled', 'confirmed')",
            (row["id"],),
        ).fetchone()
        if int(open_visits[0]):
            raise ConflictError("professional has open visits", detail=f"{open_visits[0]} open")
        conn.execute(
            "UPDATE professionals SET status = 'archived', updated_at = ?,"
            " updated_by = ? WHERE id = ?",
            (at, who, row["id"]),
        )
        audit(conn, who, "professional.archive", "professional", str(row["ref"]), {}, at)
        return pro_view(row_by_ref(conn, "professionals", ref, "professional"))


def update_professional(
    store: Store,
    *,
    actor: str,
    ref: str,
    name: str | None = None,
    practice: str | None = None,
    phone: str | None = None,
    email: str | None = None,
) -> dict[str, object]:
    """Update named fields only; at least one is required, none blank."""
    who, at = require_actor(actor), utc_now_iso()
    if name is None and practice is None and phone is None and email is None:
        raise ValidationError("update needs at least one field", detail=ref)
    with store.transaction() as conn:
        row = row_by_ref(conn, "professionals", ref, "professional")
        if row["status"] != "active":
            raise ConflictError("archived professional cannot be updated", detail=str(row["ref"]))
        new_name = (
            require_text(name, "name", max_length=120) if name is not None else str(row["name"])
        )
        old_practice = row["practice"] if isinstance(row["practice"], str) else None
        old_phone = row["phone"] if isinstance(row["phone"], str) else None
        old_email = row["email"] if isinstance(row["email"], str) else None
        new_practice, new_phone, new_email = _clean_contact(
            practice if practice is not None else old_practice,
            phone if phone is not None else old_phone,
            email if email is not None else old_email,
        )
        _check_clash(
            conn,
            kind=str(row["kind"]),
            name=new_name,
            practice=new_practice,
            email=new_email,
            exclude_ref=str(row["ref"]),
        )
        conn.execute(
            "UPDATE professionals SET name = ?, practice = ?, phone = ?,"
            " email = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (new_name, new_practice, new_phone, new_email, at, who, row["id"]),
        )
        changed = [
            f
            for f, v in (("name", name), ("practice", practice), ("phone", phone), ("email", email))
            if v is not None
        ]
        audit(
            conn,
            who,
            "professional.update",
            "professional",
            str(row["ref"]),
            {"fields": changed},
            at,
        )
        return pro_view(row_by_ref(conn, "professionals", ref, "professional"))
