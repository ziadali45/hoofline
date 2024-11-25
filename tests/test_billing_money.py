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
