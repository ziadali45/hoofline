"""Billing reports: statements, overdue sweep, late fees, metrics.

A statement's balance is the sum of its parts: open invoice
balances minus unapplied credit, with draft and void invoices
shown but excluded from money owed. The overdue sweep stores the
derived ``overdue`` status; late fees are their own new draft
invoice per overdue invoice, never an edit of the original.
"""

from __future__ import annotations

from datetime import date

from hoofline.billing_common import (
    audit,
    balance_of,
    invoice_row,
    late_fee_cents,
    owner_row,
    setting_int,
)
from hoofline.errors import NotFoundError, ValidationError
from hoofline.invoices import LineInput, create_invoice_conn, view_conn
from hoofline.records import utc_now_iso
from hoofline.store import Store
