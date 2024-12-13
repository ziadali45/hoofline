"""Owners service: creation rules, uniqueness, listing."""

import pytest

from conftest import make_owner as _add
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.owners import get_owner, list_owners, transition_owner, update_owner
from hoofline.records import Page
from hoofline.store import Store


def test_add_person_normalizes_and_audits(yard_store: Store) -> None:
    owner = _add(yard_store, email="Sam@Example.COM", phone="+442071234567")
    assert str(owner["ref"]).startswith("OWN-")
    assert owner["email"] == "sam@example.com"
    assert owner["status"] == "active" and owner["created_by"] == "jo"
    audit = yard_store.query("SELECT action, entity_id FROM audit_log")
    assert audit == [{"action": "owner.add", "entity_id": owner["ref"]}]


def test_business_requires_legal_and_person_rejects_it(yard_store: Store) -> None:
    with pytest.raises(ValidationError, match="requires legal"):
        _add(yard_store, kind="business")
    with pytest.raises(ValidationError, match="must not set legal"):
        _add(yard_store, legal_name="Sam Ltd")
    biz = _add(yard_store, "Acme Livery", kind="business", legal_name="Acme Ltd")
    assert biz["legal_name"] == "Acme Ltd"


def test_duplicate_email_conflicts_across_owners(yard_store: Store) -> None:
    _add(yard_store, email="sam@example.com")
    with pytest.raises(ConflictError, match="another owner"):
        _add(yard_store, "Other", email="SAM@example.com")
    _add(yard_store, "No Mail")
    _add(yard_store, "Also No Mail")  # null emails never clash


def test_add_rejects_bad_status_phone_and_blank_actor(yard_store: Store) -> None:
    with pytest.raises(ValidationError):
        _add(yard_store, status="suspended")
    with pytest.raises(ValidationError):
        _add(yard_store, phone="07123456789")
    with pytest.raises(ValidationError):
        _add(yard_store, actor="  ")


def test_get_missing_and_malformed_ref(yard_store: Store) -> None:
    with pytest.raises(NotFoundError):
        get_owner(yard_store, "OWN-ABC123")
    with pytest.raises(ValidationError):
        get_owner(yard_store, "HRS-ABC123")


def test_list_filters_sort_and_paging(yard_store: Store) -> None:
    _add(yard_store, "Zoe", status="prospect")
    _add(yard_store, "Amy", email="amy@example.com")
    _add(yard_store, "Acme", kind="business", legal_name="Acme Ltd")
    page = list_owners(yard_store, sort="-display_name", page=Page(limit=2))
    assert page["total"] == 3 and page["has_more"] is True
    assert [r["display_name"] for r in page["items"]] == ["Zoe", "Amy"]  # type: ignore[index]
    assert list_owners(yard_store, status="prospect")["total"] == 1
    assert list_owners(yard_store, kind="business")["total"] == 1
    assert list_owners(yard_store, search="AMY@")["total"] == 1
    with pytest.raises(ValidationError, match="sort must be"):
        list_owners(yard_store, sort="email; DROP TABLE owners")
    with pytest.raises(ValidationError):
        list_owners(yard_store, status="gone")


def test_update_fields_clear_and_conflicts(yard_store: Store) -> None:
    owner = _add(yard_store, email="sam@example.com", phone="+442071234567")
    ref = str(owner["ref"])
    _add(yard_store, "Other", email="other@example.com")
    updated = update_owner(yard_store, actor="jo", ref=ref, display_name="Sam R", clear_phone=True)
    assert updated["display_name"] == "Sam R" and updated["phone"] is None
    assert updated["email"] == "sam@example.com"  # untouched stays
    with pytest.raises(ConflictError):
        update_owner(yard_store, actor="jo", ref=ref, email="other@example.com")
    with pytest.raises(ValidationError, match="not both"):
        update_owner(yard_store, actor="jo", ref=ref, email="x@y.co", clear_email=True)
    with pytest.raises(ValidationError, match="at least one"):
        update_owner(yard_store, actor="jo", ref=ref)
    with pytest.raises(ValidationError, match="must not set legal"):
        update_owner(yard_store, actor="jo", ref=ref, legal_name="Sam Ltd")


def test_transition_round_trip_and_illegal_pairs(yard_store: Store) -> None:
    ref = str(_add(yard_store, status="prospect")["ref"])
    with pytest.raises(ConflictError, match="prospect to suspended"):
        transition_owner(yard_store, actor="jo", ref=ref, to_status="suspended")
    with pytest.raises(ConflictError, match="prospect to archived"):
        transition_owner(yard_store, actor="jo", ref=ref, to_status="archived")
    assert (
        transition_owner(yard_store, actor="jo", ref=ref, to_status="active")["status"] == "active"
    )
    assert (
        transition_owner(
            yard_store, actor="jo", ref=ref, to_status="suspended", reason="late payer"
        )["status"]
        == "suspended"
    )
    assert (
        transition_owner(yard_store, actor="jo", ref=ref, to_status="active")["status"] == "active"
    )
    transition_owner(yard_store, actor="jo", ref=ref, to_status="archived")
    with pytest.raises(ConflictError, match="archived to active"):
        transition_owner(yard_store, actor="jo", ref=ref, to_status="active")
    with pytest.raises(ConflictError, match="terminal"):
        update_owner(yard_store, actor="jo", ref=ref, display_name="New")
    actions = [r["action"] for r in yard_store.query("SELECT action FROM audit_log ORDER BY id")]
    assert actions == [
        "owner.add",
        "owner.active",
        "owner.suspended",
        "owner.active",
        "owner.archived",
    ]


def test_suspend_and_archive_blocked_by_open_obligations(yard_store: Store) -> None:
    owner = _add(yard_store)
    ref, oid = str(owner["ref"]), owner["id"]
    with yard_store.transaction() as conn:
        # Contracts (25-29) and invoices (30-34) are both real tables.
        conn.execute(
            "INSERT INTO horses (id, ref, name, breed, sex, birth_date, colour,"
            " height_cm, status, created_at, created_by, updated_at, updated_by)"
            " VALUES (1, 'HRS-TEST01', 'Test', 'Cob', 'mare', '2018-01-01', 'bay',"
            " 150, 'resident', 't', 'jo', 't', 'jo')"
        )
        conn.execute(
            "INSERT INTO contracts (id, ref, horse_id, owner_id, package,"
            " monthly_cents, starts_on, notice_days, status, created_at,"
            " created_by, updated_at, updated_by) VALUES (1, 'CON-TEST01', 1, ?,"
            " 'full', 65000, '2026-01-01', 30, 'active', 't', 'jo', 't', 'jo')",
            (oid,),
        )
        conn.execute(
            "INSERT INTO invoices (ref, owner_id, kind, period_start, period_end,"
            " status, subtotal_cents, tax_cents, total_cents, paid_cents,"
            " created_at, created_by, updated_at, updated_by)"
            " VALUES ('INV-TEST01', ?, 'manual', '2027-02-01', '2027-03-01',"
            " 'issued', 10000, 0, 10000, 2500, 't', 'jo', 't', 'jo')",
            (oid,),
        )
    with pytest.raises(ConflictError, match="active contract"):
        transition_owner(yard_store, actor="jo", ref=ref, to_status="suspended")
    with pytest.raises(ConflictError, match="unpaid invoice"):
        transition_owner(yard_store, actor="jo", ref=ref, to_status="archived")
    with yard_store.transaction() as conn:
        conn.execute("UPDATE contracts SET status = 'ended', ended_on = '2026-02-01'")
        conn.execute("UPDATE invoices SET paid_cents = total_cents")
    assert (
        transition_owner(yard_store, actor="jo", ref=ref, to_status="suspended")["status"]
        == "suspended"
    )
