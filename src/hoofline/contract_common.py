"""Shared helpers for livery contracts (migrations 25-29, group 4).

Contracts reference real owner and horse rows: ``owner_id`` and
``horse_id`` are foreign keys, and the service additionally checks
that the owner is a (co-)owner of the horse in ``horse_owners``.
Money is integer USD cents; dates are yard-local ``YYYY-MM-DD``.
Every mutation runs in ``BEGIN IMMEDIATE`` with bound parameters and
an audit entry in the same transaction. See ``docs/livery.md``.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horses import resolve_today as resolve_today
from hoofline.records import Page, new_reference, page_of, require_sort
from hoofline.store import Store, append_audit
from hoofline.validation import require_actor, require_text

PACKAGES = ("full", "part", "grass", "retirement", "rehab")
STATUSES = ("draft", "active", "suspended", "notice", "ended", "cancelled")
# One live contract per horse: these statuses occupy the horse.
LIVE_STATUSES = ("active", "suspended", "notice")
# Billing (group 5) may only charge these; suspended never bills.
BILLABLE_STATUSES = ("active", "notice")
TERMINAL_STATUSES = ("ended", "cancelled")

# Explicit state machine: any pair not listed is a ConflictError.
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "cancelled"),
    "active": ("suspended", "notice"),
    "suspended": ("active", "notice"),
    "notice": ("ended",),
    "ended": (),
    "cancelled": (),
}

MAX_MONTHLY_CENTS = 100_000_000
MAX_NOTICE_DAYS = 365


def yard_today(today: date | None = None) -> str:
    """Today as a yard-local ISO date (injected in tests)."""
    return resolve_today(today).isoformat()


def fetch_contract(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """One contract row by ``CON-`` reference, or NotFoundError."""
    cleaned = require_text(ref, "contract ref", max_length=20)
    row = conn.execute("SELECT * FROM contracts WHERE ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("contract not found", detail=cleaned)
    return dict(row)


def audit_contract(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    contract: dict[str, object],
    detail: dict[str, object],
    stamp: str,
) -> None:
    """Append the audit entry for one contract mutation."""
    append_audit(
        conn,
        actor=require_actor(actor),
        action=action,
        entity_type="contract",
        entity_id=str(contract["ref"]),
        detail=detail,
        at=stamp,
    )


def require_transition(contract: dict[str, object], target: str) -> None:
    """Raise ConflictError naming from/to for unlisted transitions."""
    current = str(contract["status"])
    if target not in TRANSITIONS.get(current, ()):
        raise ConflictError(
            f"contract cannot move from {current} to {target}",
            detail=f"{contract['ref']}: {current} -> {target}",
        )


VIEW_SELECT = (
    "SELECT c.*, h.ref AS horse_ref, h.name AS horse_name, "
    "o.ref AS owner_ref, o.display_name AS owner_name "
    "FROM contracts c JOIN horses h ON h.id = c.horse_id "
    "JOIN owners o ON o.id = c.owner_id"
)


def contract_view(row: dict[str, object]) -> dict[str, object]:
    """Public contract shape; JSON and text render these fields."""
    return {
        "id": int(str(row["id"])),
        "ref": str(row["ref"]),
        "horse_id": int(str(row["horse_id"])),
        "horse_ref": str(row["horse_ref"]),
        "horse_name": str(row["horse_name"]),
        "owner_id": int(str(row["owner_id"])),
        "owner_ref": str(row["owner_ref"]),
        "owner_name": str(row["owner_name"]),
        "package": str(row["package"]),
        "monthly_cents": int(str(row["monthly_cents"])),
        "starts_on": str(row["starts_on"]),
        "ends_on": row["ends_on"],
        "notice_days": int(str(row["notice_days"])),
        "status": str(row["status"]),
        "billable": str(row["status"]) in BILLABLE_STATUSES,
        "notice_given_on": row["notice_given_on"],
        "termination_on": row["termination_on"],
        "ended_on": row["ended_on"],
        "notice_waived": bool(row["notice_waived"]),
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
        "updated_at": str(row["updated_at"]),
        "updated_by": str(row["updated_by"]),
    }


def fetch_view(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """One contract view by reference inside a transaction."""
    cleaned = require_text(ref, "contract ref", max_length=20)
    row = conn.execute(VIEW_SELECT + " WHERE c.ref = ?", (cleaned,)).fetchone()
    if row is None:
        raise NotFoundError("contract not found", detail=cleaned)
    return contract_view(dict(row))


def check_parties(
    conn: sqlite3.Connection, horse_id: int, owner_id: int
) -> tuple[dict[str, object], dict[str, object]]:
    """Horse and owner rows, enforcing the contract party rules.

    The owner must be a (co-)owner of the horse, the owner must be
    active, and a retired or deceased horse takes no new contract.
    """
    horse_row = conn.execute("SELECT * FROM horses WHERE id = ?", (horse_id,)).fetchone()
    if horse_row is None:
        raise NotFoundError("horse not found", detail=str(horse_id))
    owner_row = conn.execute("SELECT * FROM owners WHERE id = ?", (owner_id,)).fetchone()
    if owner_row is None:
        raise NotFoundError("owner not found", detail=str(owner_id))
    horse, owner = dict(horse_row), dict(owner_row)
    share = conn.execute(
        "SELECT share_bp FROM horse_owners WHERE horse_id = ? AND owner_id = ?",
        (horse_id, owner_id),
    ).fetchone()
    if share is None:
        raise ConflictError(
            "contract owner is not a (co-)owner of the horse",
            detail=f"{owner['ref']} / {horse['ref']}",
        )
    if owner["status"] != "active":
        raise ConflictError(f"owner is {owner['status']}, not active", detail=str(owner["ref"]))
    if horse["status"] in ("retired", "deceased"):
        raise ConflictError(
            f"a {horse['status']} horse cannot take a contract",
            detail=str(horse["ref"]),
        )
    return horse, owner


def live_contract_for_horse(
    conn: sqlite3.Connection, horse_id: int, *, exclude_id: int | None = None
) -> dict[str, object] | None:
    """The horse's live contract row, if one occupies it already."""
    marks = ", ".join("?" for _ in LIVE_STATUSES)
    row = conn.execute(
        f"SELECT * FROM contracts WHERE horse_id = ? AND status IN ({marks})"
        " AND (? IS NULL OR id != ?)",
        (horse_id, *LIVE_STATUSES, exclude_id, exclude_id),
    ).fetchone()
    return dict(row) if row is not None else None


# Child tables listable through list_child; sort allow-lists per table.
CHILD_SORTS: dict[str, tuple[str, ...]] = {
    "contract_services": ("id", "code", "effective_from", "status"),
    "contract_changes": ("id", "effective_on", "field", "status"),
    "deposits": ("id", "held_on", "status", "amount_cents"),
    "contract_documents": ("id", "kind", "status", "signed_on"),
}


def list_child(
    store: Store,
    table: str,
    contract_id: int,
    *,
    page: Page,
    sort: str,
    status: str | None = None,
) -> dict[str, object]:
    """One bounded page of a contract child table, sort allow-listed."""
    allowed = CHILD_SORTS.get(table)
    if allowed is None:
        raise ConflictError("unknown contract child table", detail=table)
    field, descending = require_sort(sort, allowed)
    clause = "contract_id = ?"
    params: list[object] = [contract_id]
    if status is not None:
        clause += " AND status = ?"
        params.append(require_text(status, "status", max_length=20))
    total_row = store.query_one(f"SELECT COUNT(*) AS n FROM {table} WHERE {clause}", tuple(params))
    rows = store.query(
        f"SELECT * FROM {table} WHERE {clause} ORDER BY {field} "
        f"{'DESC' if descending else 'ASC'}, id ASC LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    return page_of(rows, int(str(total_row["n"])) if total_row else 0, page)


def touch_contract(conn: sqlite3.Connection, contract_id: int, actor: str, stamp: str) -> None:
    """Stamp ``updated_at/by`` on the contract inside ``conn``."""
    conn.execute(
        "UPDATE contracts SET updated_at = ?, updated_by = ? WHERE id = ?",
        (stamp, require_actor(actor), contract_id),
    )


def insert_contract(
    conn: sqlite3.Connection,
    who: str,
    stamp: str,
    horse: dict[str, object],
    owner: dict[str, object],
    terms: dict[str, object],
) -> str:
    """Insert a draft contract row, retrying only ref collisions."""
    for _attempt in range(5):
        ref = new_reference("CON")
        try:
            conn.execute(
                "INSERT INTO contracts (ref, horse_id, owner_id, package, monthly_cents,"
                " starts_on, ends_on, notice_days, status, created_at, created_by,"
                " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?)",
                (
                    ref,
                    horse["id"],
                    owner["id"],
                    terms["package"],
                    terms["monthly_cents"],
                    terms["starts_on"],
                    terms["ends_on"],
                    terms["notice_days"],
                    stamp,
                    who,
                    stamp,
                    who,
                ),
            )
            return ref
        except sqlite3.IntegrityError:
            continue
    raise ConflictError("could not allocate a unique contract reference")


def mutable_contract(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    """Contract row that may still change; terminal rows conflict."""
    contract = fetch_contract(conn, ref)
    if str(contract["status"]) in TERMINAL_STATUSES:
        raise ConflictError(f"a {contract['status']} contract is terminal", detail=ref)
    return contract


_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,31}$")


def clean_code(code: str) -> str:
    """Normalize an extras/deduction code: A-Z, 0-9, underscore."""
    cleaned = require_text(code, "code", max_length=32).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("code must be A-Z, 0-9, underscore", detail=cleaned)
    return cleaned
