"""Owner/horse row validation and insertion for imports.

Bundle rows and CSV rows funnel through the same validators, so an
imported owner obeys exactly the rules ``owner add`` enforces --
kind/legal-name pairing, lower-case unique email, E.164-ish phone
-- and an imported horse the identity rules of ``horse add``.
Statuses are the caller's choice: bundles may carry any lifecycle
state, CSV imports only initial states. Nothing is repaired: a bad
row is a typed error naming the field.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.errors import ValidationError
from hoofline.horses import STATUSES as HORSE_STATUSES
from hoofline.horses import date_not_future, resolve_today, validate_identity
from hoofline.owners import STATUSES as OWNER_STATUSES
from hoofline.owners import normalize_ref, validate_kind_legal
from hoofline.records import unique_ref
from hoofline.validation import (
    MAX_NAME,
    require_choice,
    require_email,
    require_phone,
    require_text,
)

Row = dict[str, object]
OWNER_FIELDS = ("ref", "kind", "display_name", "legal_name", "email", "phone", "status")
HORSE_FIELDS = (
    "ref",
    "name",
    "breed",
    "sex",
    "birth_date",
    "colour",
    "height_cm",
    "status",
    "deceased_on",
    "deceased_note",
)


def _ref(row: Row, prefix: str, *, required: bool) -> str | None:
    value = row.get("ref")
    if value is None or value == "":
        if required:
            raise ValidationError("ref is required")
        return None
    cleaned = require_text(str(value), "ref", max_length=20).upper()
    if prefix == "OWN":
        return normalize_ref(cleaned)
    suffix = cleaned[4:] if cleaned.startswith("HRS-") else ""
    if len(suffix) != 6 or not suffix.isalnum():
        raise ValidationError("horse ref must look like HRS-XXXXXX", detail=cleaned)
    return cleaned


def validate_owner_row(
    row: Row, *, statuses: tuple[str, ...] = OWNER_STATUSES, ref_required: bool = True
) -> Row:
    """Clean owner fields from one bundle/CSV row, or raise."""
    kind, legal = validate_kind_legal(
        str(row.get("kind") or ""), str(row["legal_name"]) if row.get("legal_name") else None
    )
    email, phone = row.get("email"), row.get("phone")
    return {
        "ref": _ref(row, "OWN", required=ref_required),
        "kind": kind,
        "display_name": require_text(
            str(row.get("display_name") or ""), "display name", max_length=MAX_NAME
        ),
        "legal_name": legal,
        "email": require_email(str(email)) if email else None,
        "phone": require_phone(str(phone)) if phone else None,
        "status": require_choice(str(row.get("status") or ""), "status", statuses),
    }


def validate_horse_row(
    row: Row,
    *,
    statuses: tuple[str, ...] = HORSE_STATUSES,
    ref_required: bool = True,
    today: date | None = None,
) -> Row:
    """Clean horse fields; deceased rows need date and note."""
    height = row.get("height_cm")
    fields = validate_identity(
        name=str(row.get("name") or ""),
        breed=str(row.get("breed") or ""),
        sex=str(row.get("sex") or ""),
        birth_date=str(row.get("birth_date") or ""),
        colour=str(row.get("colour") or ""),
        height_cm=height if isinstance(height, int) else -1,
        today=resolve_today(today),
    )
    status = require_choice(str(row.get("status") or ""), "status", statuses)
    deceased_on, deceased_note = row.get("deceased_on"), row.get("deceased_note")
    died: str | None
    note: str | None
    if status == "deceased":
        if not deceased_on or not deceased_note:
            raise ValidationError("deceased requires deceased_on and deceased_note")
        died = date_not_future(str(deceased_on), "deceased_on", resolve_today(today))
        note = require_text(str(deceased_note), "deceased_note")
        if str(died) < str(fields["birth_date"]):
            raise ValidationError("deceased_on is before birth_date", detail=died)
    elif deceased_on or deceased_note:
        raise ValidationError("deceased fields only apply to deceased horses")
    else:
        died, note = None, None
    return {
        "ref": _ref(row, "HRS", required=ref_required),
        **fields,
        "status": status,
        "deceased_on": died,
        "deceased_note": note,
    }


def same_fields(existing: Row, fields: Row, names: tuple[str, ...]) -> bool:
    """True when every named field already matches the import row."""
    return all(existing.get(name) == fields.get(name) for name in names)


def insert_imported(
    conn: sqlite3.Connection,
    table: str,
    fields: Row,
    actor: str,
    at: str,
    source: Row | None = None,
) -> Row:
    """Insert one validated row, allocating a ref when absent.

    Bundle rows keep their original attribution when present and
    well-formed; CSV rows are attributed to the importing actor.
    """
    values = dict(fields)
    if not values.get("ref"):
        prefix = "OWN" if table == "owners" else "HRS"
        values["ref"] = unique_ref(conn, table, prefix)
    meta = source or {}
    created_at = str(meta.get("created_at") or at)
    created_by = str(meta.get("created_by") or actor)
    updated_at = str(meta.get("updated_at") or created_at)
    updated_by = str(meta.get("updated_by") or created_by)
    columns = [*values, "created_at", "created_by", "updated_at", "updated_by"]
    marks = ", ".join("?" for _ in columns)
    conn.execute(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})",
        (*values.values(), created_at, created_by, updated_at, updated_by),
    )
    row = conn.execute(f"SELECT * FROM {table} WHERE ref = ?", (values["ref"],)).fetchone()
    return dict(row)


def existing_by_ref(conn: sqlite3.Connection, table: str, ref: object) -> Row | None:
    if not ref:
        return None
    row = conn.execute(f"SELECT * FROM {table} WHERE ref = ?", (ref,)).fetchone()
    return dict(row) if row else None
