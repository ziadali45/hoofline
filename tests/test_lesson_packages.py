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
