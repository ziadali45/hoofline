"""Owner detail records: contacts, addresses, emergency, notes.

Contacts carry exactly one primary per channel per owner: the first
contact on a channel must be primary, a second primary is a conflict
(use set-primary to swap), and removing the primary while others
remain is a conflict. Archived owners reject all detail mutations.
"""

from __future__ import annotations

import sqlite3

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.owners import audit_owner, ensure_mutable, fetch_owner, get_owner
from hoofline.records import Page, page_of, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    MAX_NAME,
    optional_text,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_country,
    require_email,
    require_int,
    require_phone,
    require_text,
)

CHANNELS = ("email", "phone")
ADDRESS_LABELS = ("home", "billing", "yard", "other")
_CONTACT_COLS = "id, owner_id, channel, value, label, is_primary, verified_at, created_at"


def _owner_for_write(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    owner = fetch_owner(conn, ref)
    ensure_mutable(owner)
    return owner


def _bool_row(row: dict[str, object], field: str) -> dict[str, object]:
    row[field] = bool(row[field])
    return row


def add_contact(
    store: Store,
    *,
    actor: str,
    ref: str,
    channel: str,
    value: str,
    is_primary: bool,
    label: str | None = None,
    verified_at: str | None = None,
) -> dict[str, object]:
    """Add an email/phone contact; primary rules are conflicts, not swaps."""
    who = require_actor(actor)
    clean_channel = require_choice(channel, "channel", CHANNELS)
    clean_value = require_email(value) if clean_channel == "email" else require_phone(value)
    if not isinstance(is_primary, bool):
        raise ValidationError("is_primary must be a boolean")
    clean_label = optional_text(label, "label", max_length=MAX_NAME)
    clean_verified = (
        parse_iso_datetime(verified_at, "verified at") if verified_at is not None else None
    )
    stamp = utc_now_iso()
    with store.transaction() as conn:
        owner = _owner_for_write(conn, ref)
        existing = conn.execute(
            "SELECT count(*), coalesce(sum(is_primary), 0) FROM owner_contacts"
            " WHERE owner_id = ? AND channel = ?",
            (owner["id"], clean_channel),
        ).fetchone()
        count, primaries = int(existing[0]), int(existing[1])
        if count == 0 and not is_primary:
            raise ConflictError("first contact on a channel must be primary", detail=clean_channel)
        if is_primary and primaries:
            raise ConflictError("channel already has a primary contact", detail=clean_channel)
        dupe = conn.execute(
            "SELECT 1 FROM owner_contacts WHERE owner_id = ? AND channel = ? AND value = ?",
            (owner["id"], clean_channel, clean_value),
        ).fetchone()
        if dupe:
            raise ConflictError("contact already exists for owner", detail=clean_value)
        cur = conn.execute(
            "INSERT INTO owner_contacts (owner_id, channel, value, label, is_primary,"
            " verified_at, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                owner["id"],
                clean_channel,
                clean_value,
                clean_label,
                int(is_primary),
                clean_verified,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        audit_owner(
            conn,
            who,
            "owner.contact_add",
            str(owner["ref"]),
            {"channel": clean_channel, "primary": is_primary},
            stamp,
        )
        row = conn.execute(
            f"SELECT {_CONTACT_COLS} FROM owner_contacts WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return _bool_row(dict(row), "is_primary")


def list_contacts(store: Store, ref: str, channel: str | None = None) -> list[dict[str, object]]:
    """Contacts for an owner, primary first within each channel."""
    owner = get_owner(store, ref)
    clause, params = "", [owner["id"]]
    if channel is not None:
        clause = " AND channel = ?"
        params.append(require_choice(channel, "channel", CHANNELS))
    rows = store.query(
        f"SELECT {_CONTACT_COLS} FROM owner_contacts WHERE owner_id = ?{clause}"
        " ORDER BY channel, is_primary DESC, id",
        tuple(params),
    )
    return [_bool_row(row, "is_primary") for row in rows]


def _fetch_contact(
    conn: sqlite3.Connection, owner_id: object, contact_id: int
) -> dict[str, object]:
    require_int(contact_id, "contact id", minimum=1)
    row = conn.execute(
        f"SELECT {_CONTACT_COLS} FROM owner_contacts WHERE id = ? AND owner_id = ?",
        (contact_id, owner_id),
    ).fetchone()
    if row is None:
        raise NotFoundError("contact not found", detail=str(contact_id))
    return dict(row)


def set_primary_contact(
    store: Store, *, actor: str, ref: str, contact_id: int
) -> dict[str, object]:
    """Swap the primary flag within the contact's channel, atomically."""
    who, stamp = require_actor(actor), utc_now_iso()
    with store.transaction() as conn:
        owner = _owner_for_write(conn, ref)
        contact = _fetch_contact(conn, owner["id"], contact_id)
        if contact["is_primary"]:
            raise ConflictError("contact is already primary", detail=str(contact_id))
        conn.execute(
            "UPDATE owner_contacts SET is_primary = 0, updated_at = ?, updated_by = ?"
            " WHERE owner_id = ? AND channel = ? AND is_primary = 1",
            (stamp, who, owner["id"], contact["channel"]),
        )
        conn.execute(
            "UPDATE owner_contacts SET is_primary = 1, updated_at = ?, updated_by = ? WHERE id = ?",
            (stamp, who, contact_id),
        )
        audit_owner(
            conn,
            who,
            "owner.contact_primary",
            str(owner["ref"]),
            {"channel": contact["channel"], "contact_id": contact_id},
            stamp,
        )
        return _bool_row(_fetch_contact(conn, owner["id"], contact_id), "is_primary")


def remove_contact(store: Store, *, actor: str, ref: str, contact_id: int) -> dict[str, object]:
    """Remove a contact; the primary cannot go while others remain."""
    who, stamp = require_actor(actor), utc_now_iso()
    with store.transaction() as conn:
        owner = _owner_for_write(conn, ref)
        contact = _fetch_contact(conn, owner["id"], contact_id)
        if contact["is_primary"]:
            others = conn.execute(
                "SELECT count(*) FROM owner_contacts WHERE owner_id = ?"
                " AND channel = ? AND id != ?",
                (owner["id"], contact["channel"], contact_id),
            ).fetchone()
            if others and int(others[0]):
                raise ConflictError(
                    "set another primary before removing this one", detail=str(contact_id)
                )
        conn.execute("DELETE FROM owner_contacts WHERE id = ?", (contact_id,))
        audit_owner(
            conn,
            who,
            "owner.contact_remove",
            str(owner["ref"]),
            {"channel": contact["channel"], "contact_id": contact_id},
            stamp,
        )
        return _bool_row(contact, "is_primary")


_ADDR_COLS = "id, owner_id, label, line1, line2, city, region, postcode, country"


def add_address(
    store: Store,
    *,
    actor: str,
    ref: str,
    label: str,
    line1: str,
    line2: str | None,
    city: str,
    region: str | None,
    postcode: str,
    country: str,
) -> dict[str, object]:
    """Add a labelled postal address; country is ISO-2, stored upper."""
    who, stamp = require_actor(actor), utc_now_iso()
    values = (
        require_choice(label, "label", ADDRESS_LABELS),
        require_text(line1, "line1"),
        optional_text(line2, "line2"),
        require_text(city, "city", max_length=MAX_NAME),
        optional_text(region, "region", max_length=MAX_NAME),
        require_text(postcode, "postcode", max_length=20),
        require_country(country),
    )
    with store.transaction() as conn:
        owner = _owner_for_write(conn, ref)
        cur = conn.execute(
            "INSERT INTO owner_addresses (owner_id, label, line1, line2, city, region,"
            " postcode, country, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (owner["id"], *values, stamp, who, stamp, who),
        )
        audit_owner(
            conn,
            who,
            "owner.address_add",
            str(owner["ref"]),
            {"label": values[0], "country": values[6]},
            stamp,
        )
        row = conn.execute(
            f"SELECT {_ADDR_COLS} FROM owner_addresses WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return dict(row)


def list_addresses(store: Store, ref: str) -> list[dict[str, object]]:
    """All addresses for an owner, oldest first."""
    owner = get_owner(store, ref)
    return store.query(
        f"SELECT {_ADDR_COLS} FROM owner_addresses WHERE owner_id = ? ORDER BY id", (owner["id"],)
    )


def _remove_detail(
    store: Store, *, actor: str, ref: str, table: str, columns: str, row_id: int, action: str
) -> dict[str, object]:
    """Delete one detail row owned by ``ref``; table/columns are internal."""
    who, stamp = require_actor(actor), utc_now_iso()
    require_int(row_id, "id", minimum=1)
    with store.transaction() as conn:
        owner = _owner_for_write(conn, ref)
        row = conn.execute(
            f"SELECT {columns} FROM {table} WHERE id = ? AND owner_id = ?", (row_id, owner["id"])
        ).fetchone()
        if row is None:
            raise NotFoundError(f"{table} row not found", detail=str(row_id))
        conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
        audit_owner(conn, who, action, str(owner["ref"]), {"id": row_id}, stamp)
        return dict(row)


def remove_address(store: Store, *, actor: str, ref: str, address_id: int) -> dict[str, object]:
    """Remove one address by id."""
    return _remove_detail(
        store,
        actor=actor,
        ref=ref,
        table="owner_addresses",
        columns=_ADDR_COLS,
        row_id=address_id,
        action="owner.address_remove",
    )


_EMERG_COLS = "id, owner_id, name, relation, phone, priority"


def add_emergency(
    store: Store,
    *,
    actor: str,
    ref: str,
    name: str,
    relation: str,
    phone: str,
    priority: int,
) -> dict[str, object]:
    """Add an emergency contact; priority is unique per owner."""
    who, stamp = require_actor(actor), utc_now_iso()
    values = (
        require_text(name, "name", max_length=MAX_NAME),
        require_text(relation, "relation", max_length=MAX_NAME),
        require_phone(phone),
        require_int(priority, "priority", minimum=1, maximum=99),
    )
    with store.transaction() as conn:
        owner = _owner_for_write(conn, ref)
        clash = conn.execute(
            "SELECT 1 FROM emergency_contacts WHERE owner_id = ? AND priority = ?",
            (owner["id"], values[3]),
        ).fetchone()
        if clash:
            raise ConflictError("emergency priority already used", detail=str(values[3]))
        cur = conn.execute(
            "INSERT INTO emergency_contacts (owner_id, name, relation, phone, priority,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (owner["id"], *values, stamp, who, stamp, who),
        )
        audit_owner(
            conn, who, "owner.emergency_add", str(owner["ref"]), {"priority": values[3]}, stamp
        )
        row = conn.execute(
            f"SELECT {_EMERG_COLS} FROM emergency_contacts WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return dict(row)


def list_emergency(store: Store, ref: str) -> list[dict[str, object]]:
    """Emergency contacts in priority order."""
    owner = get_owner(store, ref)
    return store.query(
        f"SELECT {_EMERG_COLS} FROM emergency_contacts WHERE owner_id = ? ORDER BY priority",
        (owner["id"],),
    )


def remove_emergency(store: Store, *, actor: str, ref: str, emergency_id: int) -> dict[str, object]:
    """Remove one emergency contact by id."""
    return _remove_detail(
        store,
        actor=actor,
        ref=ref,
        table="emergency_contacts",
        columns=_EMERG_COLS,
        row_id=emergency_id,
        action="owner.emergency_remove",
    )


_NOTE_COLS = "id, owner_id, body, pinned, created_at, created_by"


def add_note(store: Store, *, actor: str, ref: str, body: str, pinned: bool) -> dict[str, object]:
    """Append a note; pinned is explicit, never assumed."""
    who, stamp = require_actor(actor), utc_now_iso()
    clean_body = require_text(body, "note body", max_length=2000)
    if not isinstance(pinned, bool):
        raise ValidationError("pinned must be a boolean")
    with store.transaction() as conn:
        owner = _owner_for_write(conn, ref)
        cur = conn.execute(
            "INSERT INTO owner_notes (owner_id, body, pinned, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (owner["id"], clean_body, int(pinned), stamp, who, stamp, who),
        )
        audit_owner(conn, who, "owner.note_add", str(owner["ref"]), {"pinned": pinned}, stamp)
        row = conn.execute(
            f"SELECT {_NOTE_COLS} FROM owner_notes WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        return _bool_row(dict(row), "pinned")


def list_notes(store: Store, ref: str, page: Page | None = None) -> dict[str, object]:
    """Notes pinned-first then newest, paged through records.Page."""
    owner = get_owner(store, ref)
    chosen = page or Page()
    total_row = store.query_one(
        "SELECT count(*) AS n FROM owner_notes WHERE owner_id = ?", (owner["id"],)
    )
    rows = store.query(
        f"SELECT {_NOTE_COLS} FROM owner_notes WHERE owner_id = ?"
        " ORDER BY pinned DESC, id DESC LIMIT ? OFFSET ?",
        (owner["id"], chosen.limit, chosen.offset),
    )
    notes = [_bool_row(row, "pinned") for row in rows]
    return page_of(notes, int(str(total_row["n"])) if total_row else 0, chosen)
