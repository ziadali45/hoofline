"""User accounts on the foundation ``users`` table (migration 1).

Usernames are the actor identity every mutation names: lower-case,
3-32 chars of ``[a-z0-9._-]``, unique, never reused after
deactivation (soft state, no hard delete). Role changes and
deactivation protect the last active owner so a yard can never
lock itself out of ``user.manage``.
"""

from __future__ import annotations

import re
import sqlite3

from hoofline.access_common import audit, meta_view, paged, role
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor, require_text

_USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")


def username(value: str) -> str:
    cleaned = require_text(value, "username", max_length=32)
    if not _USERNAME.match(cleaned):
        raise ValidationError(
            "username must be 3-32 lower-case letters, digits, dot, dash, underscore",
            detail=cleaned,
        )
    return cleaned


def user_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "username": str(row["username"]),
        "display_name": str(row["display_name"]),
        "role": str(row["role"]),
        "is_active": bool(int(str(row["is_active"]))),
        **meta_view(row),
    }


def fetch_user(conn: sqlite3.Connection, name: str) -> dict[str, object]:
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username(name),)).fetchone()
    if row is None:
        raise NotFoundError("user not found", detail=name)
    return dict(row)


def add_user(
    store: Store, *, actor: str, name: str, display_name: str, user_role: str
) -> dict[str, object]:
    who, clean_name = require_actor(actor), username(name)
    clean_display = require_text(display_name, "display name", max_length=120)
    clean_role, stamp = role(user_role), utc_now_iso()
    with store.transaction() as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (clean_name,)).fetchone()
        if exists:
            raise ConflictError("username already exists", detail=clean_name)
        conn.execute(
            "INSERT INTO users (username, display_name, role, is_active,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
            (clean_name, clean_display, clean_role, stamp, who, stamp, who),
        )
        audit(conn, who, "user.create", "user", clean_name, {"role": clean_role}, stamp)
        return user_view(fetch_user(conn, clean_name))


def get_user(store: Store, name: str) -> dict[str, object]:
    return user_view(fetch_user(store.conn, name))


def list_users(
    store: Store,
    *,
    page: Page,
    sort: str = "username",
    user_role: str | None = None,
    active: bool | None = None,
) -> dict[str, object]:
    filters: list[tuple[str, object]] = []
    if user_role is not None:
        filters.append(("role", role(user_role)))
    if active is not None:
        filters.append(("is_active", 1 if active else 0))
    columns = {"username": "username", "role": "role", "created_at": "created_at"}
    return paged(
        store, table="users", filters=filters, sort=sort, columns=columns, page=page, view=user_view
    )


def _guard_last_owner(conn: sqlite3.Connection, row: dict[str, object], action: str) -> None:
    """Refuse demoting/deactivating the last active owner."""
    if row["role"] != "owner" or not int(str(row["is_active"])):
        return
    others = conn.execute(
        "SELECT COUNT(*) FROM users WHERE role = 'owner' AND is_active = 1 AND id != ?",
        (row["id"],),
    ).fetchone()
    if others is not None and int(others[0]) == 0:
        raise ConflictError(f"cannot {action} the last active owner", detail=str(row["username"]))


def set_user_role(store: Store, *, actor: str, name: str, user_role: str) -> dict[str, object]:
    who, clean_role, stamp = require_actor(actor), role(user_role), utc_now_iso()
    with store.transaction() as conn:
        row = fetch_user(conn, name)
        if clean_role != "owner":
            _guard_last_owner(conn, row, "demote")
        conn.execute(
            "UPDATE users SET role = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_role, stamp, who, row["id"]),
        )
        detail: dict[str, object] = {"from": str(row["role"]), "to": clean_role}
        audit(conn, who, "user.role", "user", str(row["username"]), detail, stamp)
        return user_view(fetch_user(conn, name))


def set_user_active(store: Store, *, actor: str, name: str, active: bool) -> dict[str, object]:
    """Activate/deactivate; deactivation is the soft terminal-ish state."""
    who, stamp = require_actor(actor), utc_now_iso()
    with store.transaction() as conn:
        row = fetch_user(conn, name)
        if bool(int(str(row["is_active"]))) == active:
            state = "active" if active else "inactive"
            raise ConflictError(f"user is already {state}", detail=str(row["username"]))
        if not active:
            _guard_last_owner(conn, row, "deactivate")
        conn.execute(
            "UPDATE users SET is_active = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (1 if active else 0, stamp, who, row["id"]),
        )
        action = "user.activate" if active else "user.deactivate"
        audit(conn, who, action, "user", str(row["username"]), {}, stamp)
        return user_view(fetch_user(conn, name))
