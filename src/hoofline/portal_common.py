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
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from hoofline.errors import PermissionDeniedError, ValidationError
from hoofline.records import check_transition, fetch_by, filtered_page, ref_of, stamp
from hoofline.records import meta_view as meta
from hoofline.store import Store, domain_audit
from hoofline.validation import require_choice, require_text

__all__ = ["check_transition", "filtered_page", "meta", "ref_of", "stamp"]

SCOPES = ("profile", "horses", "invoices", "contracts", "requests")
TOKEN_STATUSES = ("active", "revoked", "expired")
REQUEST_KINDS = ("contact_update", "horse_care", "visit", "lesson", "contract_change", "other")
REQUEST_STATUSES = ("pending", "approved", "rejected", "cancelled")
REQUEST_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("approved", "rejected", "cancelled"),
    "approved": (),
    "rejected": (),
    "cancelled": (),
}
ACCESS_ACTIONS = (
    "authenticate",
    "view",
    "request_create",
    "request_cancel",
    "request_list",
    "request_comment",
)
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
    return _canonical(set(cleaned))


def _canonical(found: set[str]) -> tuple[str, ...]:
    return tuple(scope for scope in SCOPES if scope in found)


def fetch(conn: sqlite3.Connection, table: str, ref: str) -> dict[str, object]:
    """One portal row by ref (table is static caller code) or NotFound."""
    cleaned = require_text(ref, "ref", max_length=20).upper()
    return fetch_by(conn, table, "ref", table[:-1].replace("_", " "), cleaned)


def scopes_of(conn: sqlite3.Connection, token_id: object) -> tuple[str, ...]:
    rows = conn.execute(
        "SELECT scope FROM portal_token_scopes WHERE token_id = ?", (token_id,)
    ).fetchall()
    return _canonical({str(row[0]) for row in rows})


def token_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    """Token view: scopes and lifecycle, never the hash or raw token."""
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "owner_ref": row.get("owner_ref") or ref_of(conn, "owners", row["owner_id"]),
        "label": str(row["label"]),
        "scopes": list(scopes_of(conn, row["id"])),
        "status": str(row["status"]),
        "expires_at": str(row["expires_at"]),
        "last_used_at": row["last_used_at"],
        "use_count": int(str(row["use_count"])),
        "revoked_at": row["revoked_at"],
        "revoked_by": row["revoked_by"],
        "revoke_reason": row["revoke_reason"],
        **meta(row),
    }


def request_view(conn: sqlite3.Connection, row: dict[str, object]) -> dict[str, object]:
    """Request view with owner/token/horse refs; amount is USD cents."""
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "owner_ref": row.get("owner_ref") or ref_of(conn, "owners", row["owner_id"]),
        "token_ref": ref_of(conn, "portal_tokens", row["token_id"])
        if row["token_id"] is not None
        else None,
        "horse_ref": ref_of(conn, "horses", row["horse_id"])
        if row["horse_id"] is not None
        else None,
        "kind": str(row["kind"]),
        "subject": str(row["subject"]),
        "body": str(row["body"]),
        "amount_cents": int(str(row["amount_cents"])) if row["amount_cents"] is not None else None,
        "status": str(row["status"]),
        "decided_at": row["decided_at"],
        "decided_by": row["decided_by"],
        "decision_note": row["decision_note"],
        **meta(row),
    }


def event_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "request_ref": row.get("request_ref"),
        "event": str(row["event"]),
        "actor": str(row["actor"]),
        "note": row["note"],
        "at": str(row["at"]),
    }


def access_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "token_ref": row.get("token_ref"),
        "owner_ref": row.get("owner_ref"),
        "action": str(row["action"]),
        "scope": row["scope"],
        "result": str(row["result"]),
        "reason": row["reason"],
        "actor": str(row["actor"]),
        "at": str(row["at"]),
    }


def log_access(
    conn: sqlite3.Connection,
    *,
    token_id: object,
    owner_id: object,
    action: str,
    scope: str | None,
    result: str,
    reason: str | None,
    actor: str,
    at: str,
) -> None:
    """Append one access-log row; the raw token is never recorded."""
    conn.execute(
        "INSERT INTO portal_access_log (token_id, owner_id, action, scope, result,"
        " reason, actor, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (token_id, owner_id, action, scope, result, reason, actor, at),
    )


def log_denial(
    store: Store, raw: str, *, action: str, scope: str | None, reason: str, at: str
) -> None:
    """Persist a denied attempt in its own transaction, then caller raises."""
    with store.transaction() as conn:
        row = conn.execute(
            "SELECT id, owner_id FROM portal_tokens WHERE token_hash = ?", (hash_token(raw),)
        ).fetchone()
        log_access(
            conn,
            token_id=row[0] if row else None,
            owner_id=row[1] if row else None,
            action=action,
            scope=scope,
            result="denied",
            reason=reason,
            actor=(ref_of(conn, "owners", row[1]) or "portal:unknown") if row else "portal:unknown",
            at=at,
        )


def check_principal(conn: sqlite3.Connection, raw: str, *, scope: str | None, at: str) -> Principal:
    """Resolve a raw token to its owner, or raise PermissionDenied.

    Unknown, revoked, expired, and out-of-scope tokens all deny with
    a stable reason in ``detail``; the caller access-logs the denial.
    Owner status is re-checked: a suspended/archived owner loses
    portal access even while a token is unexpired.
    """
    if not isinstance(raw, str) or not raw.startswith(TOKEN_PREFIX) or len(raw) < 20:
        raise PermissionDeniedError("portal token not recognized", detail="unknown_token")
    row = conn.execute(
        "SELECT t.*, o.ref AS owner_ref, o.status AS owner_status FROM portal_tokens t"
        " JOIN owners o ON o.id = t.owner_id WHERE t.token_hash = ?",
        (hash_token(raw),),
    ).fetchone()
    if row is None:
        raise PermissionDeniedError("portal token not recognized", detail="unknown_token")
    token = dict(row)
    if token["status"] == "revoked":
        raise PermissionDeniedError("portal token is revoked", detail="revoked")
    if token["status"] == "expired" or str(token["expires_at"]) <= at:
        raise PermissionDeniedError("portal token has expired", detail="expired")
    if token["owner_status"] != "active":
        raise PermissionDeniedError("owner is not active", detail="owner_not_active")
    scopes = scopes_of(conn, token["id"])
    if scope is not None and scope not in scopes:
        raise PermissionDeniedError(f"token lacks the {scope} scope", detail="missing_scope")
    return Principal(
        owner_id=int(str(token["owner_id"])),
        owner_ref=str(token["owner_ref"]),
        token_id=int(str(token["id"])),
        token_ref=str(token["ref"]),
        scopes=scopes,
    )


def record_use(
    conn: sqlite3.Connection, principal: Principal, *, action: str, scope: str | None, at: str
) -> None:
    """Bump use counters and access-log an allowed authentication."""
    conn.execute(
        "UPDATE portal_tokens SET last_used_at = ?, use_count = use_count + 1,"
        " updated_at = ?, updated_by = ? WHERE id = ?",
        (at, at, principal.owner_ref, principal.token_id),
    )
    log_access(
        conn,
        token_id=principal.token_id,
        owner_id=principal.owner_id,
        action=action,
        scope=scope,
        result="allowed",
        reason=None,
        actor=principal.owner_ref,
        at=at,
    )


def principal_view(principal: Principal) -> dict[str, object]:
    """The authenticated identity as JSON-ready data (no secrets)."""
    return {
        "owner_ref": principal.owner_ref,
        "token_ref": principal.token_ref,
        "scopes": list(principal.scopes),
    }


def authenticated(store: Store, raw: str, *, action: str, scope: str | None, at: str) -> Principal:
    """Authenticate for one action, logging allowed and denied alike.

    The allowed path records use in its own transaction; callers
    then read (views) or write (requests) knowing the principal.
    A denial is persisted before the PermissionDenied propagates.
    """
    try:
        with store.transaction() as conn:
            principal = check_principal(conn, raw, scope=scope, at=at)
            record_use(conn, principal, action=action, scope=scope, at=at)
    except PermissionDeniedError as err:
        log_denial(store, raw, action=action, scope=scope, reason=err.detail or "denied", at=at)
        raise
    return principal


@contextmanager
def owner_transaction(
    store: Store, raw: str, *, action: str, scope: str, at: str
) -> Iterator[tuple[sqlite3.Connection, Principal]]:
    """One BEGIN IMMEDIATE unit: authenticate, then mutate as the owner.

    Checking the token inside the write transaction closes the race
    where a token is revoked between authentication and the write.
    Denials are access-logged after rollback, then re-raised.
    """
    try:
        with store.transaction() as conn:
            principal = check_principal(conn, raw, scope=scope, at=at)
            record_use(conn, principal, action=action, scope=scope, at=at)
            yield conn, principal
    except PermissionDeniedError as err:
        log_denial(store, raw, action=action, scope=scope, reason=err.detail or "denied", at=at)
        raise
