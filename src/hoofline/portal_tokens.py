"""Portal token lifecycle: issue, list, revoke, rotate, expire.
Issuing/rotating return the raw token once; only its hash persists.
Revocation is immediate, expiry is enforced at authentication and
swept by :func:`expire_tokens`; mutations audit in-transaction.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from hoofline import portal_common as pc
from hoofline.errors import ConflictError
from hoofline.owners import fetch_owner
from hoofline.records import Page, choice_filters, format_stamp, new_reference, parse_stamp
from hoofline.store import Store
from hoofline.validation import require_actor, require_int, require_text


def _insert_token(
    conn: sqlite3.Connection,
    *,
    actor: str,
    owner: dict[str, object],
    label: str,
    scopes: tuple[str, ...],
    ttl_days: int,
    at: str,
) -> tuple[dict[str, object], str]:
    """Insert one token plus its scopes; returns (row, raw token)."""
    raw, ref = pc.new_raw_token(), new_reference("PTK")
    expires = format_stamp(parse_stamp(at, "at") + timedelta(days=ttl_days))
    cursor = conn.execute(
        "INSERT INTO portal_tokens (ref, owner_id, label, token_hash, status, expires_at,"
        " created_at, created_by, updated_at, updated_by)"
        " VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
        (ref, owner["id"], label, pc.hash_token(raw), expires, at, actor, at, actor),
    )
    for scope in scopes:
        conn.execute(
            "INSERT INTO portal_token_scopes (token_id, scope) VALUES (?, ?)",
            (cursor.lastrowid, scope),
        )
    return pc.fetch(conn, "portal_tokens", ref), raw


def _live_owner(conn: sqlite3.Connection, owner_ref: str) -> dict[str, object]:
    """Owner row, refusing portal tokens for non-active owners."""
    owner = fetch_owner(conn, owner_ref)
    if owner["status"] != "active":
        raise ConflictError("portal tokens need an active owner", detail=str(owner["status"]))
    return owner


def _ttl(ttl_days: int) -> int:
    return require_int(ttl_days, "ttl_days", minimum=1, maximum=pc.MAX_TTL_DAYS)


def issue_token(
    store: Store,
    *,
    actor: str,
    owner_ref: str,
    label: str,
    scopes: tuple[str, ...] | list[str],
    ttl_days: int = 30,
    at: str | None = None,
) -> dict[str, object]:
    """Issue a scoped, expiring token for an active owner (raw shown once)."""
    who, when = require_actor(actor), pc.stamp(at)
    clean_label = require_text(label, "label", max_length=80)
    clean_scopes = pc.validate_scopes(scopes)
    ttl = _ttl(ttl_days)
    with store.transaction() as conn:
        owner = _live_owner(conn, owner_ref)
        row, raw = _insert_token(
            conn,
            actor=who,
            owner=owner,
            label=clean_label,
            scopes=clean_scopes,
            ttl_days=ttl,
            at=when,
        )
        pc.audit(
            conn,
            who,
            "portal.token.issue",
            str(row["ref"]),
            {
                "owner_ref": owner["ref"],
                "scopes": list(clean_scopes),
                "expires_at": row["expires_at"],
            },
            when,
        )
        return {**pc.token_view(conn, row), "token": raw}


def authenticate(
    store: Store, raw_token: str, *, scope: str | None = None, at: str | None = None
) -> dict[str, object]:
    """Authenticate a raw token; allowed and denied attempts are logged."""
    when = pc.stamp(at)
    clean_scope = pc.validate_scopes((scope,))[0] if scope is not None else None
    principal = pc.authenticated(
        store, raw_token, action="authenticate", scope=clean_scope, at=when
    )
    return pc.principal_view(principal)


def get_token(store: Store, ref: str) -> dict[str, object]:
    """One token by ref; the view never carries hash or raw token."""
    return pc.token_view(store.conn, pc.fetch(store.conn, "portal_tokens", ref))


def list_tokens(
    store: Store,
    *,
    page: Page,
    sort: str = "expires_at",
    owner_ref: str | None = None,
    status: str | None = None,
    scope: str | None = None,
) -> dict[str, object]:
    """Paged tokens, filterable by owner, status, and granted scope."""
    clauses, params = choice_filters((("t.status", status, pc.TOKEN_STATUSES),))
    if owner_ref is not None:
        clauses.append("o.ref = ?")
        params.append(require_text(owner_ref, "owner ref", max_length=20).upper())
    if scope is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM portal_token_scopes s WHERE s.token_id = t.id AND s.scope = ?)"
        )
        params.append(pc.validate_scopes((scope,))[0])
    return pc.filtered_page(
        store,
        table="portal_tokens t JOIN owners o ON o.id = t.owner_id",
        select="SELECT t.*, o.ref AS owner_ref",
        clauses=clauses,
        params=params,
        page=page,
        sort=sort,
        order="t.id",
        sorts={
            "expires_at": "t.expires_at",
            "created_at": "t.created_at",
            "ref": "t.ref",
            "label": "t.label",
            "status": "t.status",
        },
        view=lambda row: pc.token_view(store.conn, row),
    )


def _revoke_row(
    conn: sqlite3.Connection, row: dict[str, object], *, actor: str, reason: str, at: str
) -> None:
    if row["status"] != "active":
        raise ConflictError(f"token is already {row['status']}", detail=str(row["ref"]))
    conn.execute(
        "UPDATE portal_tokens SET status = 'revoked', revoked_at = ?, revoked_by = ?,"
        " revoke_reason = ?, updated_at = ?, updated_by = ? WHERE id = ?",
        (at, actor, reason, at, actor, row["id"]),
    )
    pc.audit(conn, actor, "portal.token.revoke", str(row["ref"]), {"reason": reason}, at)


def revoke_token(
    store: Store, *, actor: str, ref: str, reason: str, at: str | None = None
) -> dict[str, object]:
    """Revoke an active token immediately and permanently."""
    who, when = require_actor(actor), pc.stamp(at)
    clean_reason = require_text(reason, "reason", max_length=200)
    with store.transaction() as conn:
        row = pc.fetch(conn, "portal_tokens", ref)
        _revoke_row(conn, row, actor=who, reason=clean_reason, at=when)
        return pc.token_view(conn, pc.fetch(conn, "portal_tokens", ref))


def rotate_token(
    store: Store, *, actor: str, ref: str, ttl_days: int = 30, at: str | None = None
) -> dict[str, object]:
    """Revoke a live token and issue its replacement in one transaction.

    Label and scopes carry over; the new raw token is shown once.
    Rotating an expired or revoked token conflicts: issue fresh.
    """
    who, when = require_actor(actor), pc.stamp(at)
    ttl = _ttl(ttl_days)
    with store.transaction() as conn:
        row = pc.fetch(conn, "portal_tokens", ref)
        if str(row["expires_at"]) <= when:
            raise ConflictError("token has expired; issue a fresh one", detail=ref)
        owner = _live_owner(conn, str(pc.ref_of(conn, "owners", row["owner_id"])))
        scopes = pc.scopes_of(conn, row["id"])
        _revoke_row(conn, row, actor=who, reason="rotated", at=when)
        new_row, raw = _insert_token(
            conn,
            actor=who,
            owner=owner,
            label=str(row["label"]),
            scopes=scopes,
            ttl_days=ttl,
            at=when,
        )
        pc.audit(
            conn,
            who,
            "portal.token.rotate",
            str(new_row["ref"]),
            {"rotated_from": row["ref"]},
            when,
        )
        return {**pc.token_view(conn, new_row), "token": raw, "rotated_from": row["ref"]}


def expire_tokens(store: Store, *, actor: str, at: str | None = None) -> dict[str, object]:
    """Sweep active-but-past-expiry tokens to ``expired``; idempotent.

    Authentication already denies past-expiry tokens, so the sweep
    is bookkeeping: it makes status counts honest. One audit entry
    summarizes the sweep; refs are returned for the operator.
    """
    who, when = require_actor(actor), pc.stamp(at)
    with store.transaction() as conn:
        rows = conn.execute(
            "SELECT ref FROM portal_tokens WHERE status = 'active' AND expires_at <= ?"
            " ORDER BY expires_at, id",
            (when,),
        ).fetchall()
        refs = [str(row[0]) for row in rows]
        conn.execute(
            "UPDATE portal_tokens SET status = 'expired', updated_at = ?, updated_by = ?"
            " WHERE status = 'active' AND expires_at <= ?",
            (when, who, when),
        )
        pc.audit(
            conn,
            who,
            "portal.token.expire_sweep",
            "portal_tokens",
            {"expired": len(refs), "refs": refs},
            when,
        )
    return {"expired": len(refs), "refs": refs, "at": when}


def list_access(
    store: Store,
    *,
    page: Page,
    sort: str = "at",
    result: str | None = None,
    owner_ref: str | None = None,
    action: str | None = None,
) -> dict[str, object]:
    """Paged access log for staff review (allowed and denied)."""
    clauses, params = choice_filters(
        (("a.result", result, ("allowed", "denied")), ("a.action", action, pc.ACCESS_ACTIONS))
    )
    if owner_ref is not None:
        clauses.append("o.ref = ?")
        params.append(require_text(owner_ref, "owner ref", max_length=20).upper())
    return pc.filtered_page(
        store,
        table="portal_access_log a LEFT JOIN portal_tokens t ON t.id = a.token_id"
        " LEFT JOIN owners o ON o.id = a.owner_id",
        select="SELECT a.*, t.ref AS token_ref, o.ref AS owner_ref",
        clauses=clauses,
        params=params,
        page=page,
        sort=sort,
        order="a.id",
        sorts={"at": "a.at", "result": "a.result", "action": "a.action"},
        view=pc.access_view,
    )
