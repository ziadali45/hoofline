"""Owner self-service requests and staff approvals (migrations 97-98).
Owners submit via a ``requests``-scoped token; staff approve/reject/
cancel/comment as a named actor. Transitions are explicit, append an
event, and audit in-transaction. Amounts are integer USD cents.
"""
from __future__ import annotations

import sqlite3

from hoofline import portal_common as pc
from hoofline.errors import NotFoundError
from hoofline.records import new_reference
from hoofline.store import Store
from hoofline.validation import require_choice, require_money_cents, require_text


def _event(conn: sqlite3.Connection, request_id: object, event: str,
           actor: str, note: str | None, at: str) -> None:
    conn.execute("INSERT INTO portal_request_events (request_id, event, actor, note, at)"
                 " VALUES (?, ?, ?, ?, ?)", (request_id, event, actor, note, at))


def create_request(store: Store, raw_token: str, *, kind: str, subject: str,
                   body: str, horse_ref: str | None = None,
                   amount_cents: int | None = None,
                   at: str | None = None) -> dict[str, object]:
    """Submit a request as the token's owner (``requests`` scope)."""
    when = pc.stamp(at)
    clean_kind = require_choice(kind, "kind", pc.REQUEST_KINDS)
    clean_subject = require_text(subject, "subject", max_length=120)
    clean_body = require_text(body, "body", max_length=2000)
    amount = None if amount_cents is None else require_money_cents(amount_cents, "amount_cents")
    with pc.owner_transaction(store, raw_token, action="request_create",
                              scope="requests", at=when) as (conn, principal):
        horse_id = None
        if horse_ref is not None:
            row = conn.execute(
                "SELECT h.id FROM horses h JOIN horse_owners ho ON ho.horse_id = h.id"
                " WHERE h.ref = ? AND ho.owner_id = ?",
                (require_text(horse_ref, "horse ref", max_length=20).upper(),
                 principal.owner_id)).fetchone()  # scoped: only their horses resolve
            if row is None:  # not theirs: indistinguishable from missing
                raise NotFoundError("horse not found", detail=horse_ref)
            horse_id = int(row[0])
        ref = new_reference("PRQ")
        cursor = conn.execute(
            "INSERT INTO portal_requests (ref, owner_id, token_id, horse_id, kind, subject,"
            " body, amount_cents, status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)",
            (ref, principal.owner_id, principal.token_id, horse_id, clean_kind, clean_subject,
             clean_body, amount, when, principal.owner_ref, when, principal.owner_ref))
        _event(conn, cursor.lastrowid, "submitted", principal.owner_ref, None, when)
        pc.audit(conn, principal.owner_ref, "portal.request.create", ref,
                 {"kind": clean_kind, "amount_cents": amount}, when)
        return pc.request_view(conn, pc.fetch(conn, "portal_requests", ref))
