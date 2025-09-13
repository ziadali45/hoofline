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

