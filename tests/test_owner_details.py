"""Owner details: contacts primary rule, addresses, emergency, notes."""

import pytest

from conftest import make_owner
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.owner_details import (
    add_contact,
    list_contacts,
    remove_contact,
    set_primary_contact,
)
from hoofline.owners import transition_owner
from hoofline.store import Store


def _contact(store: Store, ref: str, value: str, primary: bool,
             channel: str = "email") -> dict[str, object]:
    return add_contact(store, actor="jo", ref=ref, channel=channel,
                       value=value, is_primary=primary)


def test_contact_primary_rules(yard_store: Store) -> None:
    ref = str(make_owner(yard_store)["ref"])
    with pytest.raises(ConflictError, match="first contact"):
        _contact(yard_store, ref, "sam@example.com", False)
    first = _contact(yard_store, ref, "Sam@Example.com", True)
    assert first["value"] == "sam@example.com" and first["is_primary"] is True
    with pytest.raises(ConflictError, match="already has a primary"):
        _contact(yard_store, ref, "other@example.com", True)
    second = _contact(yard_store, ref, "other@example.com", False)
    with pytest.raises(ConflictError, match="already exists"):
        _contact(yard_store, ref, "other@example.com", False)
    phone = _contact(yard_store, ref, "+442071234567", True, channel="phone")
    assert phone["channel"] == "phone"  # primary is per channel
    assert [c["id"] for c in list_contacts(yard_store, ref, "email")] == [
        first["id"], second["id"]]
