"""Exact money arithmetic: half-up bp, qty_x100, proration, late fees."""

from __future__ import annotations

from datetime import date

import pytest

from hoofline import billing
from hoofline.errors import ValidationError


@pytest.mark.parametrize(
    ("amount", "bp", "expected"),
    [
        (10000, 1000, 1000),
        (1050, 500, 53),  # 52.5 rounds half-up, never banker's
        (1049, 500, 52),
        (1, 5000, 1),  # 0.5 cent rounds up to 1
        (0, 10000, 0),
        (-1050, 500, -53),  # sign-symmetric for credits
        (333, 3333, 111),
    ],
)
def test_bp_of_half_up(amount: int, bp: int, expected: int) -> None:
    assert billing.bp_of(amount, bp) == expected


def test_bp_of_rejects_out_of_range() -> None:
    with pytest.raises(ValidationError):
        billing.bp_of(100, 10001)
    with pytest.raises(ValidationError):
        billing.bp_of(100, -1)


@pytest.mark.parametrize(
    ("qty", "unit", "discount_bp", "tax_bp", "expected"),
    [
        (100, 10000, 0, 0, (10000, 0, 0)),
        (250, 3333, 0, 0, (8333, 0, 0)),  # 2.50 x 3333 = 8332.5 -> 8333
        (150, 1001, 0, 1000, (1502, 0, 150)),  # gross 1501.5 -> 1502
        (100, 10000, 1000, 2000, (9000, 1000, 1800)),
        (100, 1050, 500, 0, (997, 53, 0)),  # discount 52.5 -> 53
        (-100, 10000, 0, 1000, (-10000, 0, -1000)),
        (33, 100, 0, 0, (33, 0, 0)),
    ],
)
def test_line_amounts(
    qty: int, unit: int, discount_bp: int, tax_bp: int, expected: tuple[int, int, int]
) -> None:
    assert billing.line_amounts(qty, unit, discount_bp, tax_bp) == expected


@pytest.mark.parametrize(
    ("monthly", "days", "dim", "expected"),
    [
        (29000, 29, 29, 29000),  # full leap February
        (28000, 28, 28, 28000),  # full non-leap February
        (29000, 14, 29, 14000),
        (31000, 1, 31, 1000),
        (10000, 15, 30, 5000),
        (10001, 1, 2 + 26, 357),  # 10001/28 = 357.17 -> 357
        (9999, 14, 28, 5000),  # 4999.5 -> 5000 half-up
        (30000, 0, 31, 0),
    ],
)
def test_prorate_monthly(monthly: int, days: int, dim: int, expected: int) -> None:
    assert billing.prorate_monthly(monthly, days, dim) == expected


def test_prorate_rejects_impossible_days() -> None:
    with pytest.raises(ValidationError):
        billing.prorate_monthly(10000, 30, 29)
    with pytest.raises(ValidationError):
        billing.prorate_monthly(10000, 1, 27)


def test_month_segments_split_at_boundaries() -> None:
    segments = billing.month_segments(date(2028, 1, 15), date(2028, 3, 10))
    assert [(s.isoformat(), e.isoformat(), d, dim) for s, e, d, dim in segments] == [
        ("2028-01-15", "2028-02-01", 17, 31),
        ("2028-02-01", "2028-03-01", 29, 29),  # 2028 is a leap year
        ("2028-03-01", "2028-03-10", 9, 31),
    ]
    assert billing.month_segments(date(2027, 2, 1), date(2027, 3, 1)) == [
        (date(2027, 2, 1), date(2027, 3, 1), 28, 28)
    ]
    year = billing.month_segments(date(2027, 12, 20), date(2028, 1, 5))
    assert [(d, dim) for _, _, d, dim in year] == [(12, 31), (4, 31)]


def test_late_fee_cents_periods_and_cap() -> None:
    assert billing.late_fee_cents(10000, 500, 1, None) == 500
    assert billing.late_fee_cents(10000, 500, 3, None) == 1500
    assert billing.late_fee_cents(10000, 500, 3, 1200) == 1200
    assert billing.late_fee_cents(1050, 500, 1, None) == 53
    assert billing.late_fee_cents(0, 500, 2, None) == 0
    with pytest.raises(ValidationError):
        billing.late_fee_cents(10000, 500, 0, None)
