"""Scoped owner-portal views: exactly one owner's data per token.

Each view requires its scope, authenticates (logging allowed and
denied attempts), and queries strictly by the principal's owner id:
another owner's horses, invoices, or contracts can never appear.
Draft invoices stay invisible; money is integer USD cents.
"""
from __future__ import annotations

from hoofline import portal_common as pc
from hoofline.store import Store


def _profile(store: Store, principal: pc.Principal) -> dict[str, object]:
    owner = store.query_one(
        "SELECT ref, kind, display_name, legal_name, email, phone, status"
        " FROM owners WHERE id = ?", (principal.owner_id,))
    contacts = store.query(
        "SELECT channel, value, label, is_primary FROM owner_contacts"
        " WHERE owner_id = ? ORDER BY channel, is_primary DESC, id",
        (principal.owner_id,))
    addresses = store.query(
        "SELECT label, line1, line2, city, region, postcode, country"
        " FROM owner_addresses WHERE owner_id = ? ORDER BY label, id",
        (principal.owner_id,))
    for contact in contacts:
        contact["is_primary"] = bool(int(str(contact["is_primary"])))
    return {"owner": owner, "contacts": contacts, "addresses": addresses}


def _horses(store: Store, principal: pc.Principal) -> dict[str, object]:
    horses = store.query(
        "SELECT h.ref, h.name, h.breed, h.sex, h.birth_date, h.colour,"
        " h.height_cm, h.status, ho.share_bp, ho.is_primary FROM horse_owners ho"
        " JOIN horses h ON h.id = ho.horse_id WHERE ho.owner_id = ?"
        " ORDER BY h.name, h.id", (principal.owner_id,))
    for horse in horses:
        horse["is_primary"] = bool(int(str(horse["is_primary"])))
    return {"horses": horses, "horse_count": len(horses),
            "resident_count": sum(1 for h in horses if h["status"] == "resident")}
