"""Shared helpers for the owner portal (migrations 95-99).

A raw token (``hpt_...``) is shown once at issue/rotation; only its
SHA-256 hash is stored, so a database leak yields no usable token.
Tokens are scoped and expiring, every authentication attempt is
access-logged (allowed or denied, never with the raw token), and
owner self-service writes audit under the owner's own ref as actor.
Money on requests is integer USD cents. See ``docs/portal.md``.
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from dataclasses import dataclass

from hoofline.errors import NotFoundError, PermissionDeniedError, ValidationError
from hoofline.records import check_transition, filtered_page, stamp
from hoofline.records import meta_view as meta
from hoofline.store import Store, domain_audit
from hoofline.validation import require_choice, require_text

__all__ = ["check_transition", "filtered_page", "meta", "stamp"]

SCOPES = ("profile", "horses", "invoices", "contracts", "requests")
TOKEN_STATUSES = ("active", "revoked", "expired")
REQUEST_KINDS = ("contact_update", "horse_care", "visit", "lesson", "contract_change", "other")
REQUEST_STATUSES = ("pending", "approved", "rejected", "cancelled")
REQUEST_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("approved", "rejected", "cancelled"), "approved": (), "rejected": (),
    "cancelled": ()}
TOKEN_PREFIX = "hpt_"
MAX_TTL_DAYS = 365
audit = domain_audit("portal")


@dataclass(frozen=True)
class Principal:
    """An authenticated owner: who the token speaks for, and its scopes."""

    owner_id: int
    owner_ref: str
    token_id: int
    token_ref: str
    scopes: tuple[str, ...]


def hash_token(raw: str) -> str:
    """SHA-256 hex of a raw token; the only form ever stored."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_raw_token() -> str:
    """A fresh raw token; returned to the caller exactly once."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def validate_scopes(scopes: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Non-empty, duplicate-free scope set in canonical order."""
    if isinstance(scopes, str) or not scopes:
        raise ValidationError("scopes must be a non-empty list")
    cleaned = [require_choice(scope, "scope", SCOPES) for scope in scopes]
    if len(set(cleaned)) != len(cleaned):
        raise ValidationError("scopes must not repeat", detail=", ".join(cleaned))
    return tuple(scope for scope in SCOPES if scope in cleaned)


def fetch(conn: sqlite3.Connection, table: str, ref: str) -> dict[str, object]:
    """One portal row by ref (table is static caller code) or NotFound."""
    cleaned = require_text(ref, "ref", max_length=20).upper()
    row = conn.execute(f"SELECT * FROM {table} WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError(f"{table[:-1].replace('_', ' ')} not found", detail=cleaned)
    return dict(row)


def scopes_of(conn: sqlite3.Connection, token_id: object) -> tuple[str, ...]:
    rows = conn.execute(
        "SELECT scope FROM portal_token_scopes WHERE token_id = ?", (token_id,)).fetchall()
    found = {str(row[0]) for row in rows}
    return tuple(scope for scope in SCOPES if scope in found)


def owner_ref_of(conn: sqlite3.Connection, owner_id: object) -> str:
    row = conn.execute("SELECT ref FROM owners WHERE id = ?", (owner_id,)).fetchone()
    return str(row[0]) if row else "OWN-UNKNOWN"


def token_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    """Token view: scopes and lifecycle, never the hash or raw token."""
    return {"id": int(str(row["id"])), "ref": str(row["ref"]),
            "owner_ref": row.get("owner_ref") or owner_ref_of(conn, row["owner_id"]),
            "label": str(row["label"]), "scopes": list(scopes_of(conn, row["id"])),
            "status": str(row["status"]), "expires_at": str(row["expires_at"]),
            "last_used_at": row["last_used_at"], "use_count": int(str(row["use_count"])),
            "revoked_at": row["revoked_at"], "revoked_by": row["revoked_by"],
            "revoke_reason": row["revoke_reason"], **meta(row)}
