"""Contract documents register (migration 29).

Metadata only: kind, title, location, optional SHA-256 of the file,
and signing date. The file itself lives outside the database.
Voiding keeps the row with a reason; nothing is hard-deleted.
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
    optional_text,
    parse_iso_date,
    require_actor,
    require_choice,
    require_int,
    require_text,
)

KINDS = ("signed_contract", "id_proof", "insurance", "other")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _document_view(row: dict[str, object], contract_ref: str) -> dict[str, object]:
    return {
        "id": int(str(row["id"])),
        "contract_ref": contract_ref,
        "kind": str(row["kind"]),
        "title": str(row["title"]),
        "location": str(row["location"]),
        "sha256": row["sha256"],
        "signed_on": row["signed_on"],
        "status": str(row["status"]),
        "void_reason": row["void_reason"],
        "created_at": str(row["created_at"]),
        "created_by": str(row["created_by"]),
    }


def _fetch_document(conn: sqlite3.Connection, document_id: int) -> dict[str, object]:
    clean = require_int(document_id, "document_id", minimum=1)
    row = conn.execute("SELECT * FROM contract_documents WHERE id = ?", (clean,)).fetchone()
    if row is None:
        raise NotFoundError("contract document not found", detail=str(clean))
    return dict(row)


def record_document(
    store: Store,
    *,
    actor: str,
    ref: str,
    kind: str,
    title: str,
    location: str,
    sha256: str | None = None,
    signed_on: str | None = None,
) -> dict[str, object]:
    """Register one document against a non-terminal contract."""
    who = require_actor(actor)
    clean_kind = require_choice(kind, "kind", KINDS)
    clean_title = require_text(title, "title", max_length=MAX_NAME)
    clean_location = require_text(location, "location")
    clean_sha = optional_text(sha256, "sha256", max_length=64)
    if clean_sha is not None and not _SHA256.match(clean_sha.lower()):
        raise ValidationError("sha256 must be 64 hex characters", detail=clean_sha)
    clean_signed = parse_iso_date(signed_on, "signed_on") if signed_on else None
    stamp = utc_now_iso()
    with store.transaction() as conn:
        contract = cc.mutable_contract(conn, ref)
        cursor = conn.execute(
            "INSERT INTO contract_documents (contract_id, kind, title, location,"
            " sha256, signed_on, status, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, 'recorded', ?, ?, ?, ?)",
            (
                contract["id"],
                clean_kind,
                clean_title,
                clean_location,
                clean_sha.lower() if clean_sha else None,
                clean_signed,
                stamp,
                who,
                stamp,
                who,
            ),
        )
        cc.touch_contract(conn, int(str(contract["id"])), who, stamp)
        view = _document_view(_fetch_document(conn, int(cursor.lastrowid or 0)), ref)
        cc.audit_contract(conn, who, "contract.document.record", contract, view, stamp)
    return view


def void_document(store: Store, *, actor: str, document_id: int, reason: str) -> dict[str, object]:
    """Void a recorded document with a reason; the row stays."""
    who = require_actor(actor)
    clean_reason = require_text(reason, "reason")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        document = _fetch_document(conn, document_id)
        if str(document["status"]) != "recorded":
            raise ConflictError(
                f"document is already {document['status']}", detail=str(document_id)
            )
        conn.execute(
            "UPDATE contract_documents SET status = 'void', void_reason = ?,"
            " updated_at = ?, updated_by = ? WHERE id = ?",
            (clean_reason, stamp, who, document["id"]),
        )
        row = conn.execute(
            "SELECT ref FROM contracts WHERE id = ?", (document["contract_id"],)
        ).fetchone()
        ref = str(row[0]) if row else ""
        contract = cc.fetch_contract(conn, ref)
        view = _document_view(_fetch_document(conn, document_id), ref)
        cc.audit_contract(conn, who, "contract.document.void", contract, view, stamp)
    return view


def list_documents(
    store: Store, *, ref: str, page: Page, sort: str = "id", status: str | None = None
) -> dict[str, object]:
    """Bounded documents for one contract."""
    contract = cc.fetch_contract(store.conn, ref)
    result = cc.list_child(
        store,
        "contract_documents",
        int(str(contract["id"])),
        page=page,
        sort=sort,
        status=status,
    )
    items = result["items"]
    assert isinstance(items, list)
    result["items"] = [_document_view(item, ref) for item in items]
    return result
