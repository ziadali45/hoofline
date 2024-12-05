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


def list_invoices(
    store: Store,
    *,
    page: Page,
    sort: str = "period_start",
    owner_id: int | None = None,
    contract_id: int | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> dict[str, object]:
    """Paged invoices; exact filters, allow-list sort, lines included."""
    field, descending = require_sort(sort, tuple(_INVOICE_SORTS))
    clauses: list[str] = []
    params: list[object] = []
    if owner_id is not None:
        clauses.append("owner_id = ?")
        params.append(require_int(owner_id, "owner_id", minimum=1))
    if contract_id is not None:
        clauses.append("contract_id = ?")
        params.append(require_int(contract_id, "contract_id", minimum=1))
    if status is not None:
        clauses.append("status = ?")
        params.append(require_choice(status, "status", INVOICE_STATUSES))
    if kind is not None:
        clauses.append("kind = ?")
        params.append(require_choice(kind, "kind", INVOICE_KINDS))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    direction = "DESC" if descending else "ASC"
    rows = store.query(
        f"SELECT * FROM invoices{where}"
        f" ORDER BY {_INVOICE_SORTS[field]} {direction}, id LIMIT ? OFFSET ?",
        (*params, page.limit, page.offset),
    )
    total_row = store.query_one(f"SELECT COUNT(*) AS n FROM invoices{where}", tuple(params))
    total = int(str(total_row["n"])) if total_row else 0
    views = [invoice_view(row, lines_conn(store.conn, int(str(row["id"])))) for row in rows]
    return page_of(views, total, page)
