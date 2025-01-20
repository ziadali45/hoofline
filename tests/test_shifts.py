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


def test_overnight_shift_wraps_past_midnight(yard_store: Store) -> None:
    shift = make_shift(
        yard_store,
        "NIGHT",
        name="Night check",
        starts_time="22:00",
        ends_time="06:00",
        break_min=60,
        overnight=True,
    )
    assert shift["minutes"] == 420
    assert shift["overnight"] is True


def test_redefine_shift_by_code(yard_store: Store) -> None:
    make_shift(yard_store)
    changed = make_shift(yard_store, ends_time="15:00")
    assert changed["minutes"] == 510
    assert rota.list_shifts(yard_store, page=Page())["total"] == 1
    actions = [
        row["action"]
        for row in yard_store.query(
            "SELECT action FROM audit_log WHERE entity_id = 'EARLY' ORDER BY id"
        )
    ]
    assert actions == ["shift.define", "shift.redefine"]


def test_shift_status_toggle(yard_store: Store) -> None:
    make_shift(yard_store)
    off = rota.set_shift_status(yard_store, actor="mgr", code="EARLY", status="inactive")
    assert off["status"] == "inactive"
    with pytest.raises(ConflictError):
        rota.set_shift_status(yard_store, actor="mgr", code="EARLY", status="inactive")
    assert rota.list_shifts(yard_store, page=Page(), status="active")["total"] == 0
    with pytest.raises(NotFoundError):
        rota.get_shift(yard_store, "NOPE")
