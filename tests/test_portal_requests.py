"""Portal requests: owner submission, staff approvals, event trail."""
from __future__ import annotations

import pytest
from tests.portal_fixtures import STAMP, first_page, make_token, page_refs, portal_setup

from hoofline import portal
from hoofline.errors import NotFoundError, PermissionDeniedError, ValidationError
from hoofline.store import Store


def _submit(store: Store, raw: str, **over: object) -> dict[str, object]:
    args: dict[str, object] = {"kind": "horse_care", "subject": "Extra hay",
                               "body": "Please add a hay net at night.",
                               "amount_cents": 1500, "at": STAMP}
    args.update(over)
    return portal.create_request(store, raw, **args)  # type: ignore[arg-type]


def test_create_request_scoped_to_owner_and_horse(yard_store: Store) -> None:
    setup = portal_setup(yard_store)
    created = _submit(yard_store, str(setup["raw"]),
                      horse_ref=setup["amber"]["ref"])  # type: ignore[index]
    assert created["status"] == "pending"
    assert created["owner_ref"] == setup["sam"]["ref"]  # type: ignore[index]
    assert created["horse_ref"] == setup["amber"]["ref"]  # type: ignore[index]
    assert created["amount_cents"] == 1500
    assert created["created_by"] == setup["sam"]["ref"]  # type: ignore[index]
    with pytest.raises(NotFoundError):  # Ana's horse reads as missing
        _submit(yard_store, str(setup["raw"]), horse_ref=setup["bella"]["ref"])  # type: ignore[index]
    mine = portal.list_own_requests(yard_store, str(setup["raw"]),
                                    page=first_page(), at=STAMP)
    assert page_refs(mine) == [created["ref"]]
    view = portal.portal_view(yard_store, str(setup["raw"]), scope="requests", at=STAMP)
    assert view["pending_count"] == 1


def test_create_request_validation_and_scope(yard_store: Store) -> None:
    setup = portal_setup(yard_store)
    raw = str(setup["raw"])
    for over in ({"kind": "admin"}, {"subject": " "}, {"body": ""},
                 {"amount_cents": -1}, {"amount_cents": 12.5}):
        with pytest.raises(ValidationError):
            _submit(yard_store, raw, **over)
    limited = make_token(yard_store, setup["sam"], scopes=("profile",))  # type: ignore[arg-type]
    with pytest.raises(PermissionDeniedError) as denied:
        _submit(yard_store, str(limited["token"]))
    assert denied.value.detail == "missing_scope"
    assert portal.list_requests(yard_store, page=first_page())["total"] == 0
