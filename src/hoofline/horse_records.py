"""Horse ownership shares and passports (migrations 16-17).

Shares are integer basis points summing to exactly 10,000 with
exactly one primary owner, checked in the same transaction as the
write. ``owner_id`` is a plain positive integer until the owners
block lands on main (see migration 16); no owner row is invented
here. Passports carry a 15-digit microchip, unique across horses,
and a number unique per issuer.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horses import audit_horse, ensure_not_deceased, fetch_horse, owners_of
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import MAX_NAME, parse_iso_date, require_actor, require_int, require_text

Share = tuple[int, int, bool]


def validate_shares(shares: list[Share]) -> list[Share]:
    """Normalize shares or reject: sum 10,000 bp, one primary, no dupes."""
    if not shares:
        raise ValidationError("shares must not be empty")
    cleaned: list[Share] = []
    seen: set[int] = set()
    for entry in shares:
        if not isinstance(entry, tuple) or len(entry) != 3:
            raise ValidationError("each share is (owner_id, share_bp, is_primary)",
                                  detail=repr(entry))
        owner_id, share_bp, is_primary = entry
        owner = require_int(owner_id, "owner_id", minimum=1)
        bp = require_int(share_bp, "share_bp", minimum=1, maximum=10000)
        if not isinstance(is_primary, bool):
            raise ValidationError("is_primary must be true or false", detail=repr(is_primary))
        if owner in seen:
            raise ValidationError("duplicate owner in shares", detail=str(owner))
        seen.add(owner)
        cleaned.append((owner, bp, is_primary))
    primaries = sum(1 for _owner, _bp, primary in cleaned if primary)
    if primaries != 1:
        raise ValidationError("exactly one primary owner is required",
                              detail=f"{primaries} given")
    total = sum(bp for _owner, bp, _primary in cleaned)
    if total != 10000:
        raise ValidationError("shares must sum to exactly 10000 bp", detail=str(total))
    return cleaned
