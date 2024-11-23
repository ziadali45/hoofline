"""Invoice reads: one invoice with lines, and paged filtered lists."""

from __future__ import annotations

from hoofline.billing_common import INVOICE_KINDS, INVOICE_STATUSES, invoice_row
from hoofline.invoices import invoice_view, lines_conn, view_conn
from hoofline.records import Page, page_of, require_sort
from hoofline.store import Store
from hoofline.validation import require_choice, require_int

_INVOICE_SORTS = {
    "ref": "ref",
    "period_start": "period_start",
    "due_on": "due_on",
    "status": "status",
    "total_cents": "total_cents",
    "created_at": "created_at",
}


def get_invoice(store: Store, ref: str) -> dict[str, object]:
    """One invoice by reference, with lines and balance shown."""
    return view_conn(store.conn, invoice_row(store.conn, ref))
