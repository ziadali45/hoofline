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

from hoofline.access_common import audit, meta_view, role
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import utc_now_iso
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
