"""Portal token lifecycle: issue, list, revoke, rotate, expire.
Issuing/rotating return the raw token once; only its hash persists.
Revocation is immediate, expiry is enforced at authentication and
swept by :func:`expire_tokens`; mutations audit in-transaction.
"""
from __future__ import annotations

import sqlite3
from datetime import timedelta

from hoofline.errors import ConflictError, PermissionDeniedError
from hoofline.owners import fetch_owner
from hoofline.portal_common import (MAX_TTL_DAYS, Principal, audit, check_principal,
    fetch, hash_token, log_denial, new_raw_token, principal_view, record_use, stamp,
    token_view, validate_scopes)
from hoofline.records import Page, choice_filters, format_stamp, new_reference, parse_stamp
from hoofline.store import Store
from hoofline.validation import require_actor, require_int, require_text

def _insert_token(conn: sqlite3.Connection, *, actor: str, owner: dict[str, object],
                  label: str, scopes: tuple[str, ...], ttl_days: int,
                  at: str) -> tuple[dict[str, object], str]:
    """Insert one token plus its scopes; returns (row, raw token)."""
    raw, ref = new_raw_token(), new_reference("PTK")
    expires = format_stamp(parse_stamp(at, "at") + timedelta(days=ttl_days))
    cursor = conn.execute(
        "INSERT INTO portal_tokens (ref, owner_id, label, token_hash, status, expires_at,"
        " created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
        (ref, owner["id"], label, hash_token(raw), expires, at, actor, at, actor))
    for scope in scopes:
        conn.execute("INSERT INTO portal_token_scopes (token_id, scope) VALUES (?, ?)",
                     (cursor.lastrowid, scope))
    return fetch(conn, "portal_tokens", ref), raw


def issue_token(store: Store, *, actor: str, owner_ref: str, label: str,
                scopes: tuple[str, ...] | list[str], ttl_days: int = 30,
                at: str | None = None) -> dict[str, object]:
    """Issue a scoped, expiring token for an active owner (raw shown once)."""
    who, when = require_actor(actor), stamp(at)
    clean_label = require_text(label, "label", max_length=80)
    clean_scopes = validate_scopes(scopes)
    ttl = require_int(ttl_days, "ttl_days", minimum=1, maximum=MAX_TTL_DAYS)
    with store.transaction() as conn:
        owner = fetch_owner(conn, owner_ref)
        if owner["status"] != "active":
            raise ConflictError("portal tokens need an active owner",
                                detail=str(owner["status"]))
        row, raw = _insert_token(conn, actor=who, owner=owner, label=clean_label,
                                 scopes=clean_scopes, ttl_days=ttl, at=when)
        audit(conn, who, "portal.token.issue", str(row["ref"]),
              {"owner_ref": owner["ref"], "scopes": list(clean_scopes),
               "expires_at": row["expires_at"]}, when)
        return {**token_view(conn, row), "token": raw}
