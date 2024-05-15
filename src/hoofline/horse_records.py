"""Horse ownership shares and passports (migrations 16-17).

Shares are integer basis points summing to exactly 10,000 with
exactly one primary owner, checked in the same transaction as the
write. ``owner_id`` is a plain positive integer until the owners
block lands on main (see migration 16); no owner row is invented
here. Passports carry a 15-digit microchip, unique across horses,
and a number unique per issuer.
"""

from __future__ import annotations

from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.horse_queries import owners_of
from hoofline.horses import audit_horse, ensure_not_deceased, fetch_horse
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
            raise ValidationError("share is (owner_id, share_bp, is_primary)", detail=repr(entry))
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
        raise ValidationError("exactly one primary owner is required", detail=str(primaries))
    total = sum(bp for _owner, bp, _primary in cleaned)
    if total != 10000:
        raise ValidationError("shares must sum to exactly 10000 bp", detail=str(total))
    return cleaned


def set_shares(
    store: Store,
    ref: str,
    *,
    actor: str,
    shares: list[Share],
) -> list[dict[str, object]]:
    """Replace all ownership shares atomically; the old set is audited."""
    who = require_actor(actor)
    cleaned = validate_shares(shares)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        ensure_not_deceased(horse, "change owners")
        previous = owners_of(store, int(str(horse["id"])))
        conn.execute("DELETE FROM horse_owners WHERE horse_id = ?", (horse["id"],))
        for owner_id, share_bp, is_primary in cleaned:
            conn.execute(
                "INSERT INTO horse_owners (horse_id, owner_id, share_bp, is_primary,"
                " created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (horse["id"], owner_id, share_bp, int(is_primary), stamp, who, stamp, who),
            )
        total = conn.execute(
            "SELECT COALESCE(SUM(share_bp), 0) FROM horse_owners WHERE horse_id = ?",
            (horse["id"],),
        ).fetchone()
        if total is None or int(total[0]) != 10000:  # pragma: no cover - validated above
            raise ConflictError("shares do not sum to 10000 bp", detail=ref)
        audit_horse(
            conn,
            who,
            "horse.owners.set",
            horse,
            {
                "previous": previous,
                "shares": [
                    {"owner_id": o, "share_bp": bp, "is_primary": p} for o, bp, p in cleaned
                ],
            },
            stamp,
        )
    return owners_of(store, int(str(horse["id"])))


def validate_passport(
    *,
    number: str,
    issuer: str,
    issued_on: str,
    expires_on: str,
    microchip: str,
) -> dict[str, object]:
    """Passport fields: 15-digit microchip, expiry not before issue."""
    chip = require_text(microchip, "microchip", max_length=15)
    if len(chip) != 15 or not chip.isdigit():
        raise ValidationError("microchip must be exactly 15 digits", detail=chip)
    issued = parse_iso_date(issued_on, "issued_on")
    expires = parse_iso_date(expires_on, "expires_on")
    if expires < issued:
        raise ValidationError("expires_on is before issued_on", detail=expires)
    return {
        "number": require_text(number, "passport number", max_length=MAX_NAME),
        "issuer": require_text(issuer, "issuer", max_length=MAX_NAME),
        "issued_on": issued,
        "expires_on": expires,
        "microchip": chip,
    }


def get_passport(store: Store, ref: str) -> dict[str, object]:
    """The horse's passport, or NotFound naming the horse."""
    horse = fetch_horse(store.conn, ref)
    row = store.query_one("SELECT * FROM passports WHERE horse_id = ?", (horse["id"],))
    if row is None:
        raise NotFoundError("horse has no passport", detail=ref)
    return row


def set_passport(
    store: Store,
    ref: str,
    *,
    actor: str,
    number: str,
    issuer: str,
    issued_on: str,
    expires_on: str,
    microchip: str,
) -> dict[str, object]:
    """Create or replace the horse's passport; conflicts name the holder."""
    who = require_actor(actor)
    fields = validate_passport(
        number=number,
        issuer=issuer,
        issued_on=issued_on,
        expires_on=expires_on,
        microchip=microchip,
    )
    stamp = utc_now_iso()
    with store.transaction() as conn:
        horse = fetch_horse(conn, ref)
        ensure_not_deceased(horse, "set a passport")
        clash = conn.execute(
            "SELECT horse_id FROM passports WHERE horse_id != ?"
            " AND (microchip = ? OR (issuer = ? AND number = ?))",
            (horse["id"], fields["microchip"], fields["issuer"], fields["number"]),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                "microchip or passport number already registered", detail=f"horse_id {clash[0]}"
            )
        conn.execute(
            "INSERT INTO passports (horse_id, number, issuer, issued_on, expires_on,"
            " microchip, created_at, created_by, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(horse_id) DO UPDATE SET number = excluded.number,"
            " issuer = excluded.issuer, issued_on = excluded.issued_on,"
            " expires_on = excluded.expires_on, microchip = excluded.microchip,"
            " updated_at = excluded.updated_at, updated_by = excluded.updated_by",
            (
                horse["id"],
                fields["number"],
                fields["issuer"],
                fields["issued_on"],
                fields["expires_on"],
                fields["microchip"],
                stamp,
                who,
                stamp,
                who,
            ),
        )
        audit_horse(
            conn,
            who,
            "horse.passport.set",
            horse,
            {"microchip": fields["microchip"], "expires_on": fields["expires_on"]},
            stamp,
        )
    return get_passport(store, ref)
