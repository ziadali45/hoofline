"""Shared helpers for horse insurance & claims (migrations 115-119).

USD cents, ``YYYY-MM-DD`` dates, UTC ``Z`` stamps; mutations are
``BEGIN IMMEDIATE`` with audit and a named actor. Generic helpers
come from ``facility_common``. See ``docs/insurance.md``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import TYPE_CHECKING

from hoofline.errors import ConflictError, ValidationError
from hoofline.facility_common import check_transition, note_rule, paged_view, update_row
from hoofline.records import Page, fetch_by_ref, insert_meta_row
from hoofline.store import domain_audit
from hoofline.validation import parse_iso_date, require_money_cents

if TYPE_CHECKING:
    from hoofline.store import Store

# Explicit state machines: any pair not listed is a ConflictError.
POLICY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "cancelled"), "active": ("lapsed", "expired", "cancelled"),
    "lapsed": ("active", "expired", "cancelled"), "expired": (), "cancelled": ()}
CLAIM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "submitted": ("under_review", "withdrawn"),
    "under_review": ("approved", "partially_approved", "denied", "withdrawn"),
    "approved": ("paid",), "partially_approved": ("paid",),
    "denied": (), "paid": (), "withdrawn": ()}
RENEWAL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("offered", "declined", "expired"),
    "offered": ("accepted", "declined", "expired"), "accepted": ("completed",),
    "declined": (), "expired": (), "completed": ()}
OPEN_CLAIMS = ("submitted", "under_review", "approved", "partially_approved")
OPEN_CLAIMS_SQL = "('submitted', 'under_review', 'approved', 'partially_approved')"
APPROVED_CLAIMS_SQL = "('approved', 'partially_approved', 'paid')"
EXPIRY_WARN_DAYS, CLAIM_AGE_DAYS, REPORT_GRACE_DAYS = 30, 14, 90

audit = domain_audit("insurance")

_TABLES = {"policy": "insurance_policies", "coverage": "insurance_coverage",
           "claim": "insurance_claims", "payout": "insurance_payouts",
           "renewal": "insurance_renewals", "horse": "horses", "owner": "owners"}


def fetch_ref(conn: sqlite3.Connection, entity: str, ref: str) -> dict[str, object]:
    return fetch_by_ref(conn, _TABLES, entity, ref)


def positive_cents(value: int, field: str) -> int:
    """USD cents that must be strictly positive, never clamped."""
    cents = require_money_cents(value, field)
    if cents == 0:
        raise ValidationError(f"{field} must be positive", detail="0")
    return cents


def insert(conn: sqlite3.Connection, table: str, values: dict[str, object],
           actor: str, stamp: str) -> int:
    """Insert one meta-stamped row; static table/columns, bound values."""
    return insert_meta_row(conn, table, values, actor, at=stamp)


def require_status(row: dict[str, object], entity: str, expected: str) -> None:
    """Conflict unless the row is in exactly ``expected`` status."""
    if row["status"] != expected:
        raise ConflictError(f"{entity} is {row['status']}, not {expected}",
                            detail=str(row["ref"]))


def check_policy_number(conn: sqlite3.Connection, insurer: object, number: str) -> None:
    """One insurer never reuses a policy number."""
    clash = count(conn, "SELECT COUNT(*) FROM insurance_policies"
                        " WHERE insurer = ? AND policy_number = ?", (insurer, number))
    if clash:
        raise ConflictError("insurer already uses this policy_number", detail=number)


def fetch_joined(conn: sqlite3.Connection, entity: str, ref: str, select: str,
                 alias: str) -> dict[str, object]:
    """Joined row by ref; the plain fetch raises NotFound first."""
    fetch_ref(conn, entity, ref)
    row = conn.execute(select + f" WHERE {alias}.ref = ?", (ref.strip(),)).fetchone()
    return dict(row)


def count(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> int:
    """One COUNT(*) with bound params, as int."""
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


def sum_cents(conn: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> int:
    """One COALESCE(SUM(...), 0) cent total with bound params."""
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row and row[0] is not None else 0


View = Callable[[dict[str, object]], dict[str, object]]


def get_joined(store: Store, entity: str, ref: str, select: str, alias: str,
               view: View) -> dict[str, object]:
    """One joined record by ref, rendered by its domain view."""
    with store.transaction() as conn:
        return view(fetch_joined(conn, entity, ref, select, alias))


def required_note(note: str | None, label: str) -> str | None:
    """A mandatory note/reason, spelled once for every lifecycle."""
    return note_rule(note, required=True, label=label)


def before_filter(clauses: list[str], params: list[object], column: str,
                  value: str | None, field: str) -> None:
    """``column <= value`` clause when a cutoff date is present."""
    if value is not None:
        clauses.append(f"{column} <= ?")
        params.append(parse_iso_date(value, field))


def window_filter(clauses: list[str], params: list[object], column: str,
                  from_on: str | None, to_on: str | None) -> None:
    """Inclusive date-window clauses on one static column."""
    start = parse_iso_date(from_on, "from_on") if from_on is not None else None
    end = parse_iso_date(to_on, "to_on") if to_on is not None else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not precede from_on", detail=end)
    if start is not None:
        clauses.append(f"{column} >= ?")
        params.append(start)
    if end is not None:
        clauses.append(f"{column} <= ?")
        params.append(end)


def list_joined(store: Store, *, alias: str, from_where: str, where: str,
                params: list[object], page: Page, sort: str,
                sorts: dict[str, str], select: str, view: View) -> dict[str, object]:
    """One joined page; the paged_view call spelled once."""
    return paged_view(store, alias=alias, from_where=from_where + where, params=params,
                      page=page, sort=sort, sorts=sorts, select=select, where=where,
                      view=view)


_MOVES = {"policy": ("insurance_policies", POLICY_TRANSITIONS),
          "claim": ("insurance_claims", CLAIM_TRANSITIONS),
          "renewal": ("insurance_renewals", RENEWAL_TRANSITIONS)}


def move(conn: sqlite3.Connection, entity: str, row: dict[str, object], target: str,
         fields: dict[str, object], actor: str, stamp: str, action: str,
         detail: dict[str, object]) -> None:
    """Checked status move plus audit, in the caller's transaction."""
    table, transitions = _MOVES[entity]
    check_transition(transitions, entity, str(row["status"]), target)
    update_row(conn, table, row["id"], {"status": target, **fields},
               stamp=stamp, actor=actor)
    audit(conn, actor, action, str(row["ref"]),
          {"from": row["status"], "to": target, **detail}, stamp)
