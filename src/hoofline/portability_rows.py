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
from hoofline.horses import SEXES, STATUSES as HORSE_STATUSES
from hoofline.horses import date_not_future, resolve_today, validate_identity
from hoofline.owners import KINDS, STATUSES as OWNER_STATUSES
from hoofline.owners import normalize_ref
from hoofline.records import insert_meta_row, unique_ref
from hoofline.validation import (
    MAX_NAME,
    optional_text,
    require_choice,
    require_email,
    require_phone,
    require_text,
)

Row = dict[str, object]
OWNER_FIELDS = ("ref", "kind", "display_name", "legal_name", "email",
                "phone", "status")
HORSE_FIELDS = ("ref", "name", "breed", "sex", "birth_date", "colour",
                "height_cm", "status", "deceased_on", "deceased_note")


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



def validate_owner_row(row: Row, *, statuses: tuple[str, ...] = OWNER_STATUSES,
                       ref_required: bool = True) -> Row:
    """Clean owner fields from one bundle/CSV row, or raise."""
    kind = require_choice(str(row.get("kind") or ""), "kind", KINDS)
    legal = optional_text(
        str(row["legal_name"]) if row.get("legal_name") else None,
        "legal name", max_length=MAX_NAME)
    if kind == "business" and legal is None:
        raise ValidationError("business owner requires legal name")
    if kind == "person" and legal is not None:
        raise ValidationError("person owner must not set legal name", detail=legal)
    email, phone = row.get("email"), row.get("phone")
    return {
        "ref": _ref(row, "OWN", required=ref_required), "kind": kind,
        "display_name": require_text(str(row.get("display_name") or ""),
                                     "display name", max_length=MAX_NAME),
        "legal_name": legal,
        "email": require_email(str(email)) if email else None,
        "phone": require_phone(str(phone)) if phone else None,
        "status": require_choice(str(row.get("status") or ""), "status", statuses),
    }


def validate_horse_row(row: Row, *, statuses: tuple[str, ...] = HORSE_STATUSES,
                       ref_required: bool = True,
                       today: date | None = None) -> Row:
    """Clean horse fields; deceased rows need date and note."""
    height = row.get("height_cm")
    fields = validate_identity(
        name=str(row.get("name") or ""), breed=str(row.get("breed") or ""),
        sex=str(row.get("sex") or ""), birth_date=str(row.get("birth_date") or ""),
        colour=str(row.get("colour") or ""),
        height_cm=height if isinstance(height, int) else -1,
        today=resolve_today(today))
    status = require_choice(str(row.get("status") or ""), "status", statuses)
    deceased_on, deceased_note = row.get("deceased_on"), row.get("deceased_note")
    if status == "deceased":
        if not deceased_on or not deceased_note:
            raise ValidationError("deceased requires deceased_on and deceased_note")
        died: str | None = date_not_future(
            str(deceased_on), "deceased_on", resolve_today(today))
        note: str | None = require_text(str(deceased_note), "deceased_note")
        if died < str(fields["birth_date"]):
            raise ValidationError("deceased_on is before birth_date", detail=died)
    elif deceased_on or deceased_note:
        raise ValidationError("deceased fields only apply to deceased horses")
    else:
        died, note = None, None
    return {"ref": _ref(row, "HRS", required=ref_required), **fields,
            "status": status, "deceased_on": died, "deceased_note": note}
