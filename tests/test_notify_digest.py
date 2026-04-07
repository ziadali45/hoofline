"""Digests: period bounds, totals matching sources, replace."""

from __future__ import annotations

import pytest
from tests.notify_fixtures import STAMP, make_rule, page_values, queue_one

from hoofline import notifications
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


@pytest.mark.parametrize(
    ("period", "start", "end"),
    [
        ("2027-01-05", "2027-01-05", "2027-01-05"),
        ("2027-02", "2027-02-01", "2027-02-28"),
        ("2028-02", "2028-02-01", "2028-02-29"),
        ("2027-W01", "2027-01-04", "2027-01-10"),
        ("2026-W52", "2026-12-21", "2026-12-27"),
    ],
)
def test_period_bounds(period: str, start: str, end: str) -> None:
    assert notifications.period_bounds(period) == (period, start, end)


@pytest.mark.parametrize("period", ["2027-13", "2027-W54", "2027-02-30", "Jan 2027", ""])
def test_period_bounds_rejected(period: str) -> None:
    with pytest.raises(ValidationError):
        notifications.period_bounds(period)


def test_digest_totals_match_source_queries(yard_store: Store) -> None:
    make_rule(yard_store)
    make_rule(yard_store, "MAIL", channel="email")
    queue_one(yard_store, entity_id="INV-1", at="2027-01-05T09:00:00Z")
    queue_one(
        yard_store,
        rule="MAIL",
        entity_id="INV-2",
        recipient="sam@example.com",
        at="2027-01-05T10:00:00Z",
    )
    queue_one(yard_store, entity_id="INV-3", at="2027-01-06T09:00:00Z")
    notifications.send_pending(yard_store, actor="jo", at="2027-01-05T11:00:00Z")
    digest = notifications.generate_digest(
        yard_store, actor="jo", period="2027-01-05", at="2027-01-05T23:00:00Z"
    )
    assert (digest["total_count"], digest["sent_count"], digest["queued_count"]) == (2, 1, 1)
    assert digest["failed_count"] == digest["dead_count"] == 0
    body = str(digest["body"])
    assert "total: 2" in body and "invoice_due: 2" in body
    assert "log: 1" in body and "email: 1" in body
    month = notifications.generate_digest(yard_store, actor="jo", period="2027-01", at=STAMP)
    assert month["total_count"] == 3


def test_digest_replace_conflict_and_listing(yard_store: Store) -> None:
    make_rule(yard_store)
    queue_one(yard_store, at="2027-01-05T09:00:00Z")
    first = notifications.generate_digest(yard_store, actor="jo", period="2027-W01", at=STAMP)
    assert first["total_count"] == 1 and first["period_start"] == "2027-01-04"
    with pytest.raises(ConflictError, match="already generated"):
        notifications.generate_digest(yard_store, actor="jo", period="2027-W01", at=STAMP)
    queue_one(yard_store, entity_id="INV-2", at="2027-01-06T09:00:00Z")
    replaced = notifications.generate_digest(
        yard_store, actor="jo", period="2027-W01", replace=True, at=STAMP
    )
    assert replaced["id"] == first["id"] and replaced["total_count"] == 2
    assert notifications.get_digest(yard_store, "2027-W01")["total_count"] == 2
    empty = notifications.generate_digest(yard_store, actor="jo", period="2026-12", at=STAMP)
    assert empty["total_count"] == 0 and "(none)" in str(empty["body"])
    page = notifications.list_digests(yard_store, page=Page(), sort="period_start")
    assert page_values(page, "period") == ["2026-12", "2027-W01"]
    with pytest.raises(NotFoundError):
        notifications.get_digest(yard_store, "2025-01")
    with pytest.raises(ValidationError):
        notifications.list_digests(yard_store, page=Page(), sort="body")
