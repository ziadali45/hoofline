"""Included contract services / extras (migration 26).

Each extra is a coded monthly line (``qty * unit_cents``) effective
from a date; removal stamps ``effective_to`` and keeps the row, so
past invoices can always be explained. One active row per code per
contract. Extras may be added to draft/active/suspended/notice
contracts, never to terminal ones.
"""

from __future__ import annotations

import re
import sqlite3

from hoofline import contract_common as cc
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page, utc_now_iso
from hoofline.store import Store
from hoofline.validation import (
    MAX_NAME,
    parse_iso_date,
    require_actor,
    require_int,
    require_money_cents,
    require_text,
)

_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,31}$")
MAX_QTY = 1000


def _clean_code(code: str) -> str:
    cleaned = require_text(code, "code", max_length=32).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("code must be A-Z, 0-9, underscore", detail=cleaned)
    return cleaned


def _service_view(row: dict[str, object], contract_ref: str) -> dict[str, object]:
    qty, unit = int(str(row["qty"])), int(str(row["unit_cents"]))
    return {
        "id": int(str(row["id"])),
        "contract_ref": contract_ref,
        "code": str(row["code"]),
        "description": str(row["description"]),
        "qty": qty,
        "unit_cents": unit,
        "monthly_cents": qty * unit,
        "effective_from": str(row["effective_from"]),
        "effective_to": row["effective_to"],
        "status": str(row["status"]),
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
    }


def _mutable_contract(conn: sqlite3.Connection, ref: str) -> dict[str, object]:
    contract = cc.fetch_contract(conn, ref)
    if str(contract["status"]) in cc.TERMINAL_STATUSES:
        raise ConflictError(f"a {contract['status']} contract is terminal", detail=ref)
    return contract


def add_service(
    store: Store,
    *,
    actor: str,
    ref: str,
    code: str,
    description: str,
    qty: int,
    unit_cents: int,
    effective_from: str,
) -> dict[str, object]:
    """Add one active extra line to a non-terminal contract."""
    who = require_actor(actor)
    clean_code = _clean_code(code)
    clean_desc = require_text(description, "description", max_length=MAX_NAME)
    clean_qty = require_int(qty, "qty", minimum=1, maximum=MAX_QTY)
    clean_unit = require_money_cents(unit_cents, "unit_cents")
    starts = parse_iso_date(effective_from, "effective_from")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        contract = _mutable_contract(conn, ref)
        if starts < str(contract["starts_on"]):
            raise ValidationError("effective_from before starts_on", detail=starts)
        clash = conn.execute(
            "SELECT id FROM contract_services WHERE contract_id = ? AND code = ?"
            " AND status = 'active'",
            (contract["id"], clean_code),
        ).fetchone()
        if clash is not None:
            raise ConflictError("active service code already exists", detail=clean_code)
        cursor = conn.execute(
            "INSERT INTO contract_services (contract_id, code, description, qty,"
            " unit_cents, effective_from, status, created_at, created_by,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)",
            (
                contract["id"],
                clean_code,
                clean_desc,
                clean_qty,
                clean_unit,
                starts,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        cc.touch_contract(conn, int(str(contract["id"])), who, stamp)
        row = conn.execute(
            "SELECT * FROM contract_services WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        view = _service_view(dict(row), ref)
        cc.audit_contract(conn, who, "contract.service.add", contract, view, stamp)
    return view


def remove_service(
    store: Store, *, actor: str, ref: str, code: str, effective_to: str
) -> dict[str, object]:
    """Remove an active extra from a date; the row stays as history."""
    who = require_actor(actor)
    clean_code = _clean_code(code)
    ends = parse_iso_date(effective_to, "effective_to")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        contract = _mutable_contract(conn, ref)
        row = conn.execute(
            "SELECT * FROM contract_services WHERE contract_id = ? AND code = ?"
            " AND status = 'active'",
            (contract["id"], clean_code),
        ).fetchone()
        if row is None:
            raise NotFoundError("active service not found", detail=clean_code)
        if ends <= str(row["effective_from"]):
            raise ValidationError("effective_to must be after effective_from", detail=ends)
        conn.execute(
            "UPDATE contract_services SET status = 'removed', effective_to = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (ends, stamp, who, row["id"]),
        )
        cc.touch_contract(conn, int(str(contract["id"])), who, stamp)
        updated = conn.execute(
            "SELECT * FROM contract_services WHERE id = ?", (row["id"],)
        ).fetchone()
        view = _service_view(dict(updated), ref)
        cc.audit_contract(conn, who, "contract.service.remove", contract, view, stamp)
    return view


def list_services(
    store: Store, *, ref: str, page: Page, sort: str = "code", status: str | None = None
) -> dict[str, object]:
    """Bounded page of extras with the active monthly total."""
    contract = cc.fetch_contract(store.conn, ref)
    result = cc.list_child(
        store,
        "contract_services",
        int(str(contract["id"])),
        page=page,
        sort=sort,
        status=status,
    )
    items = result["items"]
    assert isinstance(items, list)
    result["items"] = [_service_view(item, ref) for item in items]
    result["active_monthly_cents"] = services_monthly_cents(store, ref)
    return result


def services_monthly_cents(store: Store, ref: str) -> int:
    """Sum of active extras, ``qty * unit_cents``, in USD cents."""
    contract = cc.fetch_contract(store.conn, ref)
    row = store.query_one(
        "SELECT COALESCE(SUM(qty * unit_cents), 0) AS total FROM contract_services"
        " WHERE contract_id = ? AND status = 'active'",
        (contract["id"],),
    )
    return int(str(row["total"])) if row else 0
