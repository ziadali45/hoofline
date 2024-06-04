"""Turnout sessions: out/in, overlap, snapshot, resting paddock."""

import pytest

from hoofline.errors import ConflictError, ValidationError
from hoofline.paddocks import add_paddock, set_paddock_status
from hoofline.records import Page
from hoofline.store import Store
from hoofline.turnout import add_horse, create_group, remove_horse
from hoofline.turnout_sessions import get_session, list_sessions, turnout_in, turnout_out


def _group(store: Store, name: str, paddock_name: str, horses: list[int]) -> int:
    paddock = add_paddock(store, actor="sam", name=paddock_name, area_m2=8000,
                          capacity_horses=4, surface="grass")
    group = create_group(store, actor="sam", name=name,
                         paddock_id=int(str(paddock["id"])))
    group_id = int(str(group["id"]))
    for horse in horses:
        add_horse(store, actor="sam", group_id=group_id, horse_id=horse)
    return group_id


def test_out_then_in_round_trip(yard_store: Store) -> None:
    group_id = _group(yard_store, "Morning", "Top", [7, 8])
    session = turnout_out(yard_store, actor="sam", group_id=group_id,
                          yard_date="2027-01-05", out_at="2027-01-05T08:00:00Z")
    assert session["status"] == "out" and session["horse_ids"] == [7, 8]
    closed = turnout_in(yard_store, actor="jo", session_id=int(str(session["id"])),
                        in_at="2027-01-05T12:30:00Z")
    assert closed["status"] == "in" and closed["in_at"] == "2027-01-05T12:30:00Z"
    assert get_session(yard_store, int(str(session["id"])))["horse_ids"] == [7, 8]


def test_empty_group_cannot_turn_out(yard_store: Store) -> None:
    group_id = _group(yard_store, "Morning", "Top", [])
    with pytest.raises(ConflictError, match="no horses"):
        turnout_out(yard_store, actor="sam", group_id=group_id,
                    yard_date="2027-01-05", out_at="2027-01-05T08:00:00Z")


def test_overlapping_sessions_rejected(yard_store: Store) -> None:
    first = _group(yard_store, "Morning", "Top", [7])
    second = _group(yard_store, "Afternoon", "River", [7, 9])
    turnout_out(yard_store, actor="sam", group_id=first,
                yard_date="2027-01-05", out_at="2027-01-05T08:00:00Z")
    with pytest.raises(ConflictError, match="overlapping"):
        turnout_out(yard_store, actor="sam", group_id=second,
                    yard_date="2027-01-05", out_at="2027-01-05T09:00:00Z")


def test_second_turnout_after_in_allowed(yard_store: Store) -> None:
    group_id = _group(yard_store, "Morning", "Top", [7])
    first = turnout_out(yard_store, actor="sam", group_id=group_id,
                        yard_date="2027-01-05", out_at="2027-01-05T08:00:00Z")
    turnout_in(yard_store, actor="sam", session_id=int(str(first["id"])),
               in_at="2027-01-05T10:00:00Z")
    second = turnout_out(yard_store, actor="sam", group_id=group_id,
                         yard_date="2027-01-05", out_at="2027-01-05T10:00:00Z")
    assert second["status"] == "out"
    page = list_sessions(yard_store, page=Page(), yard_date="2027-01-05")
    assert page["total"] == 2


def test_session_time_validation(yard_store: Store) -> None:
    group_id = _group(yard_store, "Morning", "Top", [7])
    with pytest.raises(ValidationError, match="yard date"):
        turnout_out(yard_store, actor="sam", group_id=group_id,
                    yard_date="2027-01-05", out_at="2027-01-06T08:00:00Z")
    session = turnout_out(yard_store, actor="sam", group_id=group_id,
                          yard_date="2027-01-05", out_at="2027-01-05T08:00:00Z")
    with pytest.raises(ValidationError, match="after out_at"):
        turnout_in(yard_store, actor="sam", session_id=int(str(session["id"])),
                   in_at="2027-01-05T08:00:00Z")
    with pytest.raises(ValidationError, match="yard date"):
        turnout_in(yard_store, actor="sam", session_id=int(str(session["id"])),
                   in_at="2027-01-06T08:00:00Z")


def test_resting_paddock_blocks_turnout(yard_store: Store) -> None:
    paddock = add_paddock(yard_store, actor="sam", name="Top", area_m2=8000,
                          capacity_horses=4, surface="grass")
    paddock_id = int(str(paddock["id"]))
    group = create_group(yard_store, actor="sam", name="Morning", paddock_id=paddock_id)
    group_id = int(str(group["id"]))
    add_horse(yard_store, actor="sam", group_id=group_id, horse_id=7)
    set_paddock_status(yard_store, actor="sam", paddock_id=paddock_id, target="resting")
    with pytest.raises(ConflictError, match="resting"):
        turnout_out(yard_store, actor="sam", group_id=group_id,
                    yard_date="2027-01-05", out_at="2027-01-05T08:00:00Z")


def test_membership_snapshot_survives_edits(yard_store: Store) -> None:
    group_id = _group(yard_store, "Morning", "Top", [7, 8])
    session = turnout_out(yard_store, actor="sam", group_id=group_id,
                          yard_date="2027-01-05", out_at="2027-01-05T08:00:00Z")
    turnout_in(yard_store, actor="sam", session_id=int(str(session["id"])),
               in_at="2027-01-05T10:00:00Z")
    remove_horse(yard_store, actor="sam", group_id=group_id, horse_id=8)
    assert get_session(yard_store, int(str(session["id"])))["horse_ids"] == [7, 8]
