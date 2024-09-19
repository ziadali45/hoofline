"""Prepaid packages: sale, balance, expiry, credit lifecycle."""

import pytest

from conftest import lesson_setup, make_owner
from hoofline import lesson
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store

START = "2027-01-10T10:00:00Z"


def sell(store: Store, setup: dict[str, str], **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "owner_ref": setup["owner"],
        "type_code": setup["type"],
        "credits_total": 4,
        "expires_on": "2027-06-30",
        "price_cents": 20000,
        "today": "2027-01-01",
    }
    args.update(over)
    return lesson.sell_package(store, **args)  # type: ignore[arg-type]


def book_with(
    store: Store, setup: dict[str, str], package_ref: str, **over: object
) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "type_code": setup["type"],
        "instructor_ref": setup["instructor"],
        "starts_at": START,
        "riders": [(setup["owner"], "Sam Reed", setup["horse"])],
        "package_ref": package_ref,
    }
    args.update(over)
    return lesson.book_lesson(store, **args)  # type: ignore[arg-type]


def test_sell_and_balance(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = sell(yard_store, setup)
    assert str(package["ref"]).startswith("PKG-")
    assert package["credits_remaining"] == 4
    assert package["expired"] is False
    balance = lesson.package_balance(yard_store, str(package["ref"]), today="2027-07-01")
    assert balance["expired"] is True
    listed = lesson.list_packages(yard_store, page=Page(), owner_ref=setup["owner"])
    assert listed["total"] == 1
    with pytest.raises(NotFoundError):
        lesson.package_balance(yard_store, "PKG-XXXXXX")


@pytest.mark.parametrize(
    ("over", "error"),
    [
        ({"credits_total": 0}, ValidationError),
        ({"credits_total": 1001}, ValidationError),
        ({"price_cents": -1}, ValidationError),
        ({"expires_on": "30/06/2027"}, ValidationError),
        ({"expires_on": "2026-12-31"}, ConflictError),
        ({"owner_ref": "OWN-XXXXXX"}, NotFoundError),
        ({"type_code": "NOPE"}, NotFoundError),
        ({"actor": " "}, ValidationError),
    ],
)
def test_sell_rejects_bad_input(
    yard_store: Store, over: dict[str, object], error: type[Exception]
) -> None:
    setup = lesson_setup(yard_store)
    with pytest.raises(error):
        sell(yard_store, setup, **over)
    assert lesson.list_packages(yard_store, page=Page())["total"] == 0


def test_credit_reserved_then_consumed_on_completion(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = sell(yard_store, setup)
    booked = book_with(yard_store, setup, str(package["ref"]))
    assert booked["credit_state"] == "reserved"
    assert booked["package_ref"] == package["ref"]
    balance = lesson.package_balance(yard_store, str(package["ref"]))
    assert (balance["credits_used"], balance["credits_remaining"]) == (1, 3)
    completed = lesson.complete_lesson(yard_store, actor="jo", ref=str(booked["ref"]))
    assert completed["credit_state"] == "consumed"
    balance = lesson.package_balance(yard_store, str(package["ref"]))
    assert balance["credits_used"] == 1


def test_no_show_keeps_credit_consumed(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = sell(yard_store, setup)
    booked = book_with(yard_store, setup, str(package["ref"]))
    shown = lesson.no_show_lesson(yard_store, actor="jo", ref=str(booked["ref"]))
    assert shown["status"] == "no_show"
    assert shown["credit_state"] == "consumed"
    assert lesson.package_balance(yard_store, str(package["ref"]))["credits_used"] == 1


def test_cancel_at_exactly_24h_refunds(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = sell(yard_store, setup)
    booked = book_with(yard_store, setup, str(package["ref"]))
    cancelled = lesson.cancel_lesson(
        yard_store, actor="jo", ref=str(booked["ref"]), at="2027-01-09T10:00:00Z"
    )
    assert cancelled["credit_state"] == "refunded"
    assert lesson.package_balance(yard_store, str(package["ref"]))["credits_used"] == 0


def test_cancel_inside_24h_forfeits(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = sell(yard_store, setup)
    booked = book_with(yard_store, setup, str(package["ref"]))
    cancelled = lesson.cancel_lesson(
        yard_store,
        actor="jo",
        ref=str(booked["ref"]),
        at="2027-01-09T10:00:01Z",
        reason="rider ill",
    )
    assert cancelled["credit_state"] == "forfeited"
    assert cancelled["cancel_reason"] == "rider ill"
    assert lesson.package_balance(yard_store, str(package["ref"]))["credits_used"] == 1


def test_cancel_inside_24h_waive_refunds_with_reason(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = sell(yard_store, setup)
    booked = book_with(yard_store, setup, str(package["ref"]))
    with pytest.raises(ValidationError, match="waive requires a reason"):
        lesson.cancel_lesson(
            yard_store,
            actor="jo",
            ref=str(booked["ref"]),
            at="2027-01-10T09:00:00Z",
            waive=True,
        )
    cancelled = lesson.cancel_lesson(
        yard_store,
        actor="jo",
        ref=str(booked["ref"]),
        at="2027-01-10T09:00:00Z",
        waive=True,
        reason="yard flooded",
    )
    assert cancelled["credit_state"] == "refunded"
    assert lesson.package_balance(yard_store, str(package["ref"]))["credits_used"] == 0
    detail = yard_store.query_one(
        "SELECT detail_json FROM audit_log WHERE action = 'lesson.cancelled'"
    )
    assert detail is not None
    assert '"waived": true' in str(detail["detail_json"])


def test_expired_package_credit_unusable(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = sell(yard_store, setup, expires_on="2027-01-09")
    with pytest.raises(ConflictError, match="expired"):
        book_with(yard_store, setup, str(package["ref"]))
    # Expiry on the lesson date itself is still usable.
    ok = sell(yard_store, setup, expires_on="2027-01-10")
    booked = book_with(yard_store, setup, str(ok["ref"]))
    assert booked["credit_state"] == "reserved"
    assert lesson.package_balance(yard_store, str(package["ref"]))["credits_used"] == 0


def test_package_owner_type_and_balance_guards(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    other = make_owner(yard_store, "Alex Kim")
    package = sell(yard_store, setup, credits_total=1)
    with pytest.raises(ConflictError, match="not a rider"):
        book_with(
            yard_store,
            setup,
            str(package["ref"]),
            riders=[(str(other["ref"]), "Alex Kim", None)],
        )
    lesson.set_lesson_type(
        yard_store,
        actor="jo",
        code="GROUP",
        name="Group",
        duration_min=60,
        price_cents=3000,
        max_riders=6,
        tax_bp=0,
    )
    with pytest.raises(ConflictError, match="different lesson type"):
        book_with(yard_store, setup, str(package["ref"]), type_code="GROUP")
    book_with(yard_store, setup, str(package["ref"]))
    with pytest.raises(ConflictError, match="no credits remaining"):
        book_with(
            yard_store,
            setup,
            str(package["ref"]),
            starts_at="2027-01-12T10:00:00Z",
        )


def test_waive_misuse_rejected(yard_store: Store) -> None:
    setup = lesson_setup(yard_store)
    package = sell(yard_store, setup)
    booked = book_with(yard_store, setup, str(package["ref"]))
    with pytest.raises(ValidationError, match="waive only applies"):
        lesson.cancel_lesson(
            yard_store,
            actor="jo",
            ref=str(booked["ref"]),
            at="2027-01-01T10:00:00Z",
            waive=True,
            reason="early anyway",
        )
    assert lesson.get_lesson(yard_store, str(booked["ref"]))["status"] == "booked"
