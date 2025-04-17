"""Shift definitions: minutes, overnight wrap, redefine, lifecycle."""

from __future__ import annotations

import pytest

from hoofline import rota
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def make_shift(store: Store, code: str = "EARLY", **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "mgr",
        "code": code,
        "name": "Early yard",
        "starts_time": "06:00",
        "ends_time": "14:00",
        "break_min": 30,
        "overnight": False,
    }
    args.update(over)
    return rota.define_shift(store, **args)  # type: ignore[arg-type]


def test_shift_minutes_minus_break(yard_store: Store) -> None:
    shift = make_shift(yard_store)
    assert shift["minutes"] == 450
    assert shift["overnight"] is False
    assert rota.get_shift(yard_store, "early")["code"] == "EARLY"


@pytest.mark.parametrize(
    "over",
    [
        {"starts_time": "14:00", "ends_time": "06:00"},
        {"starts_time": "06:00", "ends_time": "14:00", "overnight": True},
        {"starts_time": "6am"},
        {"starts_time": "24:00"},
        {"break_min": 480},
        {"break_min": -5},
        {"ends_time": "06:00"},
        {"code": "bad code!"},
    ],
)
def test_shift_rejects_bad_windows(yard_store: Store, over: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_shift(yard_store, **over)
