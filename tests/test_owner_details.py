"""Owner details: contacts primary rule, addresses, emergency, notes."""

import pytest

from conftest import make_owner
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.owner_details import (
    add_address,
    add_contact,
    add_emergency,
    list_addresses,
    list_contacts,
    list_emergency,
    remove_address,
    remove_contact,
    remove_emergency,
    set_primary_contact,
)
from hoofline.owner_details import add_note as _add_note
from hoofline.owner_details import list_notes as _list_notes
from hoofline.owners import transition_owner
from hoofline.store import Store


def _contact(
    store: Store, ref: str, value: str, primary: bool, channel: str = "email"
) -> dict[str, object]:
    return add_contact(store, actor="jo", ref=ref, channel=channel, value=value, is_primary=primary)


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
    assert [c["id"] for c in list_contacts(yard_store, ref, "email")] == [first["id"], second["id"]]


def test_set_primary_swap_and_remove_guards(yard_store: Store) -> None:
    ref = str(make_owner(yard_store)["ref"])
    first = _contact(yard_store, ref, "sam@example.com", True)
    second = _contact(yard_store, ref, "other@example.com", False)
    with pytest.raises(ConflictError, match="already primary"):
        set_primary_contact(yard_store, actor="jo", ref=ref, contact_id=int(str(first["id"])))
    swapped = set_primary_contact(
        yard_store, actor="jo", ref=ref, contact_id=int(str(second["id"]))
    )
    assert swapped["is_primary"] is True
    primaries = [c for c in list_contacts(yard_store, ref) if c["is_primary"]]
    assert [c["id"] for c in primaries] == [second["id"]]
    with pytest.raises(ConflictError, match="another primary"):
        remove_contact(yard_store, actor="jo", ref=ref, contact_id=int(str(second["id"])))
    remove_contact(yard_store, actor="jo", ref=ref, contact_id=int(str(first["id"])))
    remove_contact(yard_store, actor="jo", ref=ref, contact_id=int(str(second["id"])))
    assert list_contacts(yard_store, ref) == []
    with pytest.raises(NotFoundError):
        remove_contact(yard_store, actor="jo", ref=ref, contact_id=999)


def test_contact_validation_and_archived_owner(yard_store: Store) -> None:
    ref = str(make_owner(yard_store)["ref"])
    with pytest.raises(ValidationError):
        _contact(yard_store, ref, "not-an-email", True)
    with pytest.raises(ValidationError):
        _contact(yard_store, ref, "+123", True, channel="phone")
    transition_owner(yard_store, actor="jo", ref=ref, to_status="archived")
    with pytest.raises(ConflictError, match="terminal"):
        _contact(yard_store, ref, "sam@example.com", True)


def test_address_round_trip_and_country(yard_store: Store) -> None:
    ref = str(make_owner(yard_store)["ref"])
    addr = add_address(
        yard_store,
        actor="jo",
        ref=ref,
        label="billing",
        line1="1 Stable Lane",
        line2=None,
        city="York",
        region=None,
        postcode="YO1 1AA",
        country="gb",
    )
    assert addr["country"] == "GB" and addr["label"] == "billing"
    assert [a["id"] for a in list_addresses(yard_store, ref)] == [addr["id"]]
    with pytest.raises(ValidationError):
        add_address(
            yard_store,
            actor="jo",
            ref=ref,
            label="home",
            line1="x",
            line2=None,
            city="York",
            region=None,
            postcode="YO1",
            country="GBR",
        )
    with pytest.raises(ValidationError):
        add_address(
            yard_store,
            actor="jo",
            ref=ref,
            label="work",
            line1="x",
            line2=None,
            city="York",
            region=None,
            postcode="YO1",
            country="GB",
        )
    remove_address(yard_store, actor="jo", ref=ref, address_id=int(str(addr["id"])))
    assert list_addresses(yard_store, ref) == []


def test_emergency_priority_unique_and_ordered(yard_store: Store) -> None:
    ref = str(make_owner(yard_store)["ref"])
    add_emergency(
        yard_store,
        actor="jo",
        ref=ref,
        name="Pat",
        relation="partner",
        phone="+442071234568",
        priority=2,
    )
    first = add_emergency(
        yard_store,
        actor="jo",
        ref=ref,
        name="Kim",
        relation="sister",
        phone="+442071234569",
        priority=1,
    )
    assert [e["name"] for e in list_emergency(yard_store, ref)] == ["Kim", "Pat"]
    with pytest.raises(ConflictError, match="priority already used"):
        add_emergency(
            yard_store,
            actor="jo",
            ref=ref,
            name="Lee",
            relation="friend",
            phone="+442071234560",
            priority=1,
        )
    with pytest.raises(ValidationError):
        add_emergency(
            yard_store,
            actor="jo",
            ref=ref,
            name="Lee",
            relation="friend",
            phone="07123",
            priority=3,
        )
    remove_emergency(yard_store, actor="jo", ref=ref, emergency_id=int(str(first["id"])))
    assert [e["name"] for e in list_emergency(yard_store, ref)] == ["Pat"]


def test_notes_pinned_first_and_paged(yard_store: Store) -> None:
    ref = str(make_owner(yard_store)["ref"])
    _add_note(yard_store, actor="jo", ref=ref, body="first", pinned=False)
    _add_note(yard_store, actor="jo", ref=ref, body="gate code on file", pinned=True)
    _add_note(yard_store, actor="jo", ref=ref, body="third", pinned=False)
    page = _list_notes(yard_store, ref)
    assert page["total"] == 3
    bodies = [n["body"] for n in page["items"]]  # type: ignore[index]
    assert bodies == ["gate code on file", "third", "first"]
    with pytest.raises(ValidationError):
        _add_note(yard_store, actor="jo", ref=ref, body="  ", pinned=False)
