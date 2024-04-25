"""Owners service: yard clients, person or business.

Email is lower-case and unique across owners; phone is E.164-ish.
Business owners must carry a legal name, person owners must not.
Status moves only along ``TRANSITIONS``; archived is terminal. Every
write names its actor, binds SQL, and audits in the same transaction.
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


def normalize_ref(ref: str) -> str:
    """Validate an ``OWN-XXXXXX`` reference, normalized upper case."""
    cleaned = require_text(ref, "owner ref", max_length=12).upper()
    suffix = cleaned[4:] if cleaned.startswith("OWN-") else ""
    if len(suffix) != 6 or not suffix.isalnum():
        raise ValidationError("owner ref must look like OWN-XXXXXX", detail=cleaned)
    return cleaned


def fetch_owner(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Fetch one owner row by ref inside ``conn`` or raise NotFound."""
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM owners WHERE ref = ?", (normalize_ref(ref),)
    ).fetchone()
    if row is None:
        raise NotFoundError("owner not found", detail=normalize_ref(ref))
    return dict(row)


def ensure_mutable(owner: dict[str, object]) -> None:
    """Archived owners are terminal: no mutation of any kind."""
    if owner["status"] == "archived":
        raise ConflictError("archived owner is terminal", detail=str(owner["ref"]))


def _check_email_free(
    conn: sqlite3.Connection, email: str | None, *, exclude_id: object = None
) -> None:
    if email is None:
        return
    row = conn.execute("SELECT id, ref FROM owners WHERE email = ?", (email,)).fetchone()
    if row is not None and row[0] != exclude_id:
        raise ConflictError("email already belongs to another owner", detail=str(row[1]))


def audit_owner(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    ref: str,
    detail: dict[str, object],
    at: str,
) -> None:
    append_audit(
        conn,
        actor=actor,
        action=action,
        entity_type="owner",
        entity_id=ref,
        detail=detail,
        at=at,
    )


def add_owner(
    store: Store,
    *,
    actor: str,
    kind: str,
    display_name: str,
    legal_name: str | None,
    email: str | None,
    phone: str | None,
    status: str,
) -> dict[str, object]:
    """Create an owner as prospect or active; audited as ``owner.add``."""
    who = require_actor(actor)
    clean_kind, clean_legal = _validate_kind_legal(kind, legal_name)
    name = require_text(display_name, "display name", max_length=MAX_NAME)
    clean_email = require_email(email) if email is not None else None
    clean_phone = require_phone(phone) if phone is not None else None
    clean_status = require_choice(status, "status", ADD_STATUSES)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        _check_email_free(conn, clean_email)
        ref = new_reference("OWN")
        for _ in range(5):
            clash = conn.execute("SELECT 1 FROM owners WHERE ref = ?", (ref,)).fetchone()
            if clash is None:
                break
            ref = new_reference("OWN")
        else:
            raise ConflictError("could not allocate a unique owner ref")
        conn.execute(
            "INSERT INTO owners (ref, kind, display_name, legal_name, email, phone,"
            " status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ref,
                clean_kind,
                name,
                clean_legal,
                clean_email,
                clean_phone,
                clean_status,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        audit_owner(
            conn, who, "owner.add", ref, {"kind": clean_kind, "status": clean_status}, stamp
        )
        return fetch_owner(conn, ref)


def get_owner(store: Store, ref: str) -> dict[str, object]:
    """Return one owner by ref (read-only, no actor needed)."""
    row = store.query_one(f"SELECT {_COLUMNS} FROM owners WHERE ref = ?", (normalize_ref(ref),))
    if row is None:
        raise NotFoundError("owner not found", detail=normalize_ref(ref))
    return row


def list_owners(
    store: Store,
    *,
    status: str | None = None,
    kind: str | None = None,
    search: str | None = None,
    sort: str = "display_name",
    page: Page | None = None,
) -> dict[str, object]:
    """List owners with validated filters, sort allow-list, and paging."""
    field, descending = require_sort(sort, SORTS)
    clauses: list[str] = []
    params: list[object] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", STATUSES))
    if kind is not None:
        clauses.append("kind = ?")
        params.append(require_choice(kind, "kind", KINDS))
    if search is not None:
        needle = f"%{require_text(search, 'search', max_length=MAX_NAME).lower()}%"
        clauses.append(
            "(lower(display_name) LIKE ? OR lower(coalesce(email, '')) LIKE ? OR lower(ref) LIKE ?)"
        )
        params.extend([needle, needle, needle])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    total_row = store.query_one(f"SELECT count(*) AS n FROM owners {where}", tuple(params))
    total = int(str(total_row["n"])) if total_row else 0
    chosen = page or Page()
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT {_COLUMNS} FROM owners {where} "
        f"ORDER BY {field} {direction}, ref ASC LIMIT ? OFFSET ?",  # field is allow-listed
        (*params, chosen.limit, chosen.offset),
    )
    return page_of(rows, total, chosen)


def update_owner(
    store: Store,
    *,
    actor: str,
    ref: str,
    display_name: str | None = None,
    legal_name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    clear_email: bool = False,
    clear_phone: bool = False,
) -> dict[str, object]:
    """Update named fields only; clearing needs its explicit flag.

    Passing both a value and its clear flag, or no field at all, is a
    validation error rather than a silent no-op.
    """
    who = require_actor(actor)
    if email is not None and clear_email:
        raise ValidationError("pass email or clear_email, not both")
    if phone is not None and clear_phone:
        raise ValidationError("pass phone or clear_phone, not both")
    changes: dict[str, object] = {}
    if display_name is not None:
        changes["display_name"] = require_text(display_name, "display name", max_length=MAX_NAME)
    if legal_name is not None:
        changes["legal_name"] = require_text(legal_name, "legal name", max_length=MAX_NAME)
    if email is not None:
        changes["email"] = require_email(email)
    elif clear_email:
        changes["email"] = None
    if phone is not None:
        changes["phone"] = require_phone(phone)
    elif clear_phone:
        changes["phone"] = None
    if not changes:
        raise ValidationError("update needs at least one field")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        owner = fetch_owner(conn, ref)
        ensure_mutable(owner)
        merged_legal = changes.get("legal_name", owner["legal_name"])
        _validate_kind_legal(
            str(owner["kind"]), str(merged_legal) if merged_legal is not None else None
        )
        new_email = changes.get("email")
        _check_email_free(conn, str(new_email) if new_email else None, exclude_id=owner["id"])
        assignments = ", ".join(f"{column} = ?" for column in changes)
        conn.execute(
            f"UPDATE owners SET {assignments}, updated_at = ?, updated_by = ? WHERE id = ?",
            (*changes.values(), stamp, who, owner["id"]),
        )
        audit_owner(
            conn, who, "owner.update", str(owner["ref"]), {"fields": sorted(changes)}, stamp
        )
        return fetch_owner(conn, str(owner["ref"]))


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {str(row[1]) for row in rows}


def open_obligations(conn: sqlite3.Connection, owner_id: object) -> list[str]:
    """Active contracts / unpaid invoices blocking suspend or archive.

    Contracts and billing land in later groups; when their tables do
    not exist yet there is nothing to block on, and once they exist
    this guard starts enforcing without an owners change.
    """
    blockers: list[str] = []
    if {"owner_id", "status"} <= _table_columns(conn, "contracts"):
        row = conn.execute(
            "SELECT count(*) FROM contracts WHERE owner_id = ? AND status IN ('active', 'notice')",
            (owner_id,),
        ).fetchone()
        if row and int(row[0]):
            blockers.append(f"{int(row[0])} active contract(s)")
    cols = _table_columns(conn, "invoices")
    if {"owner_id", "status", "total_cents", "paid_cents"} <= cols:
        row = conn.execute(
            "SELECT count(*) FROM invoices WHERE owner_id = ?"
            " AND status IN ('issued', 'part_paid', 'overdue')"
            " AND total_cents > paid_cents",
            (owner_id,),
        ).fetchone()
        if row and int(row[0]):
            blockers.append(f"{int(row[0])} unpaid invoice(s)")
    return blockers


def transition_owner(
    store: Store, *, actor: str, ref: str, to_status: str, reason: str | None = None
) -> dict[str, object]:
    """Move an owner along TRANSITIONS; anything else is a conflict.

    Suspending or archiving with an active contract or unpaid invoice
    is blocked by :func:`open_obligations`.
    """
    who = require_actor(actor)
    target = require_choice(to_status, "status", STATUSES)
    clean_reason = optional_text(reason, "reason")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        owner = fetch_owner(conn, ref)
        current = str(owner["status"])
        if target not in TRANSITIONS[current]:
            raise ConflictError(
                f"owner cannot move from {current} to {target}", detail=str(owner["ref"])
            )
        if target in ("suspended", "archived"):
            blockers = open_obligations(conn, owner["id"])
            if blockers:
                raise ConflictError(
                    f"cannot move owner to {target}: " + ", ".join(blockers),
                    detail=str(owner["ref"]),
                )
        conn.execute(
            "UPDATE owners SET status = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (target, stamp, who, owner["id"]),
        )
        detail: dict[str, object] = {"from": current, "to": target}
        if clean_reason is not None:
            detail["reason"] = clean_reason
        audit_owner(conn, who, f"owner.{target}", str(owner["ref"]), detail, stamp)
        return fetch_owner(conn, str(owner["ref"]))
