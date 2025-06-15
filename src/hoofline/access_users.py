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

from hoofline.access_common import meta_view
from hoofline.errors import NotFoundError, ValidationError
from hoofline.validation import require_text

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

