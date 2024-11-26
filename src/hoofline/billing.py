"""Pricing and billing: public facade over the billing modules.

Implementation lives in :mod:`hoofline.pricing` (price list),
:mod:`hoofline.invoices` plus ``invoice_queries`` /
``invoice_lifecycle`` / ``billing_generate`` (invoices),
:mod:`hoofline.payments`, :mod:`hoofline.credits`, and
:mod:`hoofline.billing_report` (statement, overdue, late fees,
metrics, settings), with shared arithmetic in
:mod:`hoofline.billing_common`. See ``docs/billing.md``.
"""

from __future__ import annotations

from hoofline.billing_common import (
    CREDIT_STATUSES,
    CREDIT_TRANSITIONS,
    INVOICE_KINDS,
    INVOICE_STATUSES,
    INVOICE_TRANSITIONS,
    PAYMENT_METHODS,
    PAYMENT_STATUSES,
    PAYMENT_TRANSITIONS,
    bp_of,
    late_fee_cents,
    line_amounts,
    prorate_monthly,
)
from hoofline.billing_generate import generate_invoice, livery_lines, month_segments
from hoofline.billing_report import (
    billing_health,
    billing_metrics,
    billing_settings,
    generate_late_fees,
    overdue_sweep,
    set_billing_setting,
    statement,
)
from hoofline.credits import (
    apply_credit,
    credit_view,
    get_credit,
    issue_credit,
    list_credits,
)
from hoofline.invoice_lifecycle import issue_invoice, void_invoice
from hoofline.invoice_line_ops import add_line, add_price_line
from hoofline.invoice_queries import get_invoice, list_invoices
from hoofline.invoices import (
    LineInput,
    create_invoice,
    invoice_view,
    line_view,
)
from hoofline.payments import (
    bounce_payment,
    clear_payment,
    get_payment,
    list_payments,
    payment_view,
    record_payment,
)
from hoofline.pricing import (
    deactivate_price,
    get_price,
    list_prices,
    price_view,
    set_price,
)

__all__ = [
    "CREDIT_STATUSES",
    "CREDIT_TRANSITIONS",
    "INVOICE_KINDS",
    "INVOICE_STATUSES",
    "INVOICE_TRANSITIONS",
    "PAYMENT_METHODS",
    "PAYMENT_STATUSES",
    "PAYMENT_TRANSITIONS",
    "LineInput",
    "add_line",
    "add_price_line",
    "apply_credit",
    "billing_health",
    "billing_metrics",
    "billing_settings",
    "bounce_payment",
    "bp_of",
    "clear_payment",
    "create_invoice",
    "credit_view",
    "deactivate_price",
    "generate_invoice",
    "generate_late_fees",
    "get_credit",
    "get_invoice",
    "get_payment",
    "get_price",
    "invoice_view",
    "issue_credit",
    "issue_invoice",
    "late_fee_cents",
    "line_amounts",
    "line_view",
    "list_credits",
    "list_invoices",
    "list_payments",
    "list_prices",
    "livery_lines",
    "month_segments",
    "overdue_sweep",
    "payment_view",
    "price_view",
    "prorate_monthly",
    "record_payment",
    "set_billing_setting",
    "set_price",
    "statement",
    "void_invoice",
]
