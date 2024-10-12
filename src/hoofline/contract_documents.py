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
    row = conn.execute(
        "SELECT * FROM contract_documents WHERE id = ?", (clean,)
    ).fetchone()
    if row is None:
        raise NotFoundError("contract document not found", detail=str(clean))
    return dict(row)
