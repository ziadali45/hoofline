"""Owner self-service requests and staff approvals (migrations 97-98).
Owners submit via a ``requests``-scoped token; staff approve/reject/
cancel/comment as a named actor. Transitions are explicit, append an
event, and audit in-transaction. Amounts are integer USD cents.
"""

from __future__ import annotations

import sqlite3

from hoofline import portal_common as pc
from hoofline.errors import NotFoundError
from hoofline.records import Page, choice_filters, new_reference
from hoofline.store import Store
from hoofline.validation import require_actor, require_choice, require_money_cents, require_text


def _event(
    conn: sqlite3.Connection, request_id: object, event: str, actor: str, note: str | None, at: str
) -> None:
    conn.execute(
        "INSERT INTO portal_request_events (request_id, event, actor, note, at)"
        " VALUES (?, ?, ?, ?, ?)",
        (request_id, event, actor, note, at),
    )


def create_request(
    store: Store,
    raw_token: str,
    *,
    kind: str,
    subject: str,
    body: str,
    horse_ref: str | None = None,
    amount_cents: int | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Submit a request as the token's owner (``requests`` scope)."""
    when = pc.stamp(at)
    clean_kind = require_choice(kind, "kind", pc.REQUEST_KINDS)
    clean_subject = require_text(subject, "subject", max_length=120)
    clean_body = require_text(body, "body", max_length=2000)
    amount = None if amount_cents is None else require_money_cents(amount_cents, "amount_cents")
    with pc.owner_transaction(
        store, raw_token, action="request_create", scope="requests", at=when
    ) as (conn, principal):
        horse_id = None
        if horse_ref is not None:
            row = conn.execute(
                "SELECT h.id FROM horses h JOIN horse_owners ho ON ho.horse_id = h.id"
                " WHERE h.ref = ? AND ho.owner_id = ?",
                (require_text(horse_ref, "horse ref", max_length=20).upper(), principal.owner_id),
            ).fetchone()  # scoped: only their horses resolve
            if row is None:  # not theirs: indistinguishable from missing
                raise NotFoundError("horse not found", detail=horse_ref)
            horse_id = int(row[0])
        ref = new_reference("PRQ")
        cursor = conn.execute(
            "INSERT INTO portal_requests (ref, owner_id, token_id, horse_id, kind, subject,"
            " body, amount_cents, status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)",
            (
                ref,
                principal.owner_id,
                principal.token_id,
                horse_id,
                clean_kind,
                clean_subject,
                clean_body,
                amount,
                when,
                principal.owner_ref,
                when,
                principal.owner_ref,
            ),
        )
        _event(conn, cursor.lastrowid, "submitted", principal.owner_ref, None, when)
        pc.audit(
            conn,
            principal.owner_ref,
            "portal.request.create",
            ref,
            {"kind": clean_kind, "amount_cents": amount},
            when,
        )
        return pc.request_view(conn, pc.fetch(conn, "portal_requests", ref))


_SORTS = {
    "created_at": "r.created_at",
    "ref": "r.ref",
    "status": "r.status",
    "kind": "r.kind",
    "amount_cents": "r.amount_cents",
}


def _page(
    store: Store, *, page: Page, sort: str, clauses: list[str], params: list[object]
) -> dict[str, object]:
    return pc.filtered_page(
        store, table="portal_requests r JOIN owners o ON o.id = r.owner_id",
        select="SELECT r.*, o.ref AS owner_ref", clauses=clauses, params=params,
        page=page, sort=sort, order="r.id", sorts=_SORTS,
        view=lambda row: pc.request_view(store.conn, row))


def list_requests(store: Store, *, page: Page, sort: str = "created_at",
                  status: str | None = None, kind: str | None = None,
                  owner_ref: str | None = None) -> dict[str, object]:
    """Staff queue: every owner's requests, filterable."""
    clauses, params = choice_filters((("r.status", status, pc.REQUEST_STATUSES),
                                      ("r.kind", kind, pc.REQUEST_KINDS)))
    if owner_ref is not None:
        clauses.append("o.ref = ?")
        params.append(require_text(owner_ref, "owner ref", max_length=20).upper())
    return _page(store, page=page, sort=sort, clauses=clauses, params=params)


def list_own_requests(store: Store, raw_token: str, *, page: Page,
                      sort: str = "created_at", status: str | None = None,
                      at: str | None = None) -> dict[str, object]:
    """The token owner's requests only (``requests`` scope)."""
    principal = pc.authenticated(store, raw_token, action="request_list",
                                 scope="requests", at=pc.stamp(at))
    clauses, params = choice_filters((("r.status", status, pc.REQUEST_STATUSES),))
    clauses.append("r.owner_id = ?")
    params.append(principal.owner_id)
    return _page(store, page=page, sort=sort, clauses=clauses, params=params)


def get_request(store: Store, ref: str) -> dict[str, object]:
    """One request by ref (staff view)."""
    return pc.request_view(store.conn, pc.fetch(store.conn, "portal_requests", ref))


def _decide_row(conn: sqlite3.Connection, row: dict[str, object], *, target: str,
                actor: str, note: str, at: str) -> dict[str, object]:
    pc.check_transition(pc.REQUEST_TRANSITIONS, "portal request",
                        str(row["status"]), target)
    conn.execute(
        "UPDATE portal_requests SET status = ?, decided_at = ?, decided_by = ?,"
        " decision_note = ?, updated_at = ?, updated_by = ? WHERE id = ?",
        (target, at, actor, note, at, actor, row["id"]))
    _event(conn, row["id"], target, actor, note, at)
    pc.audit(conn, actor, f"portal.request.{target}", str(row["ref"]),
             {"note": note}, at)
    return pc.request_view(conn, pc.fetch(conn, "portal_requests", str(row["ref"])))


def _staff_decide(store: Store, actor: str, ref: str, target: str,
                  note: str, at: str | None) -> dict[str, object]:
    who, when = require_actor(actor), pc.stamp(at)
    clean_note = require_text(note, "note", max_length=500)
    with store.transaction() as conn:
        row = pc.fetch(conn, "portal_requests", ref)
        return _decide_row(conn, row, target=target, actor=who,
                           note=clean_note, at=when)


def decide_request(store: Store, *, actor: str, ref: str, decision: str,
                   note: str, at: str | None = None) -> dict[str, object]:
    """Staff approval/rejection of a pending request, note required."""
    target = require_choice(decision, "decision", ("approved", "rejected"))
    return _staff_decide(store, actor, ref, target, note, at)


def cancel_request(store: Store, *, actor: str, ref: str, reason: str,
                   at: str | None = None) -> dict[str, object]:
    """Staff cancellation of a pending request, reason required."""
    return _staff_decide(store, actor, ref, "cancelled", reason, at)


def _own_row(conn: sqlite3.Connection, principal: pc.Principal,
             ref: str) -> dict[str, object]:
    """The principal's request by ref; another owner's reads as missing."""
    row = pc.fetch(conn, "portal_requests", ref)
    if int(str(row["owner_id"])) != principal.owner_id:
        raise NotFoundError("portal request not found", detail=ref)
    return row


def cancel_own_request(store: Store, raw_token: str, *, ref: str, reason: str,
                       at: str | None = None) -> dict[str, object]:
    """Owner cancels their own pending request via token."""
    when = pc.stamp(at)
    clean_reason = require_text(reason, "reason", max_length=500)
    with pc.owner_transaction(store, raw_token, action="request_cancel",
                              scope="requests", at=when) as (conn, principal):
        return _decide_row(conn, _own_row(conn, principal, ref), target="cancelled",
                           actor=principal.owner_ref, note=clean_reason, at=when)


def _comment_row(conn: sqlite3.Connection, row: dict[str, object], *,
                 actor: str, note: str, at: str) -> dict[str, object]:
    _event(conn, row["id"], "comment", actor, note, at)
    pc.audit(conn, actor, "portal.request.comment", str(row["ref"]),
             {"note": note}, at)
    return pc.request_view(conn, row)


def comment_request(store: Store, *, actor: str, ref: str, note: str,
                    at: str | None = None) -> dict[str, object]:
    """Staff comment on a request; status is unchanged."""
    who, when = require_actor(actor), pc.stamp(at)
    clean_note = require_text(note, "note", max_length=1000)
    with store.transaction() as conn:
        row = pc.fetch(conn, "portal_requests", ref)
        return _comment_row(conn, row, actor=who, note=clean_note, at=when)


def comment_own_request(store: Store, raw_token: str, *, ref: str, note: str,
                        at: str | None = None) -> dict[str, object]:
    """Owner comment on their own request via token."""
    when = pc.stamp(at)
    clean_note = require_text(note, "note", max_length=1000)
    with pc.owner_transaction(store, raw_token, action="request_comment",
                              scope="requests", at=when) as (conn, principal):
        return _comment_row(conn, _own_row(conn, principal, ref),
                            actor=principal.owner_ref, note=clean_note, at=when)


def list_request_events(store: Store, ref: str, *, page: Page,
                        sort: str = "at") -> dict[str, object]:
    """Append-only event trail for one request (staff view)."""
    request = pc.fetch(store.conn, "portal_requests", ref)
    return pc.filtered_page(
        store, table="portal_request_events e JOIN portal_requests r"
                     " ON r.id = e.request_id",
        select="SELECT e.*, r.ref AS request_ref",
        clauses=["e.request_id = ?"], params=[request["id"]],
        page=page, sort=sort, order="e.id",
        sorts={"at": "e.at", "event": "e.event", "actor": "e.actor"},
        view=pc.event_view)
