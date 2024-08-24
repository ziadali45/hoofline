"""Billing CLI handlers: argparse namespace in, payload dict out.

Text rendering reuses the yard ``render_payload`` so ``--json``
and text mirror the same fields. Line specs for manual invoices
are ``CODE:QTY_X100:UNIT_CENTS:TAX_BP:DISCOUNT_BP:DESCRIPTION``;
malformed specs raise ValidationError naming the spec, never a
silent skip or default.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from hoofline import billing
from hoofline.errors import HooflineError, ValidationError
from hoofline.records import Page
from hoofline.store import Store
from hoofline.yard_cli import render_payload

Result = tuple[dict[str, object], str, int]
Handler = Callable[[Store, argparse.Namespace], dict[str, object]]


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def parse_line_spec(spec: str) -> billing.LineInput:
    """Parse one ``--line`` spec; every field is explicit."""
    parts = spec.split(":", 5)
    if len(parts) != 6:
        raise ValidationError(
            "line spec must be CODE:QTY_X100:UNIT_CENTS:TAX_BP:DISCOUNT_BP:DESCRIPTION",
            detail=spec,
        )
    code, qty, unit, tax, discount, description = parts
    try:
        numbers = [int(value) for value in (qty, unit, tax, discount)]
    except ValueError:
        raise ValidationError("line spec numbers must be integers", detail=spec) from None
    return billing.LineInput(
        code=code, description=description, qty_x100=numbers[0],
        unit_cents=numbers[1], tax_bp=numbers[2], discount_bp=numbers[3],
    )
