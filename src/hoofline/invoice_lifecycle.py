"""Invoice issue and void (migration 31 state machine).

Issuing stamps ``issued_on`` and ``due_on = issued_on + terms_days``
where terms come from the invoice, an explicit argument, or the
``billing_terms_days`` setting — never a silent built-in default.
Voiding a draft is plain; voiding an issued invoice requires zero
live payments and creates a credit note for the full total applied
back to the invoice, so the balance closes with an audit trail
instead of history being edited away.
"""

from __future__ import annotations

from hoofline.billing_common import (
    INVOICE_TRANSITIONS,
    audit,
    balance_of,
    check_transition,
    due_date,
    invoice_row,
    resolve_terms_days,
)
from hoofline.credits import apply_credit_conn, insert_credit_conn
from hoofline.errors import ConflictError, ValidationError
from hoofline.invoices import view_conn
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import parse_iso_date, require_actor, require_text


def issue_invoice(
    store: Store,
    *,
    actor: str,
    invoice_ref: str,
    issued_on: str,
    terms_days: int | None = None,
) -> dict[str, object]:
    """Move draft -> issued, stamping issued/due dates from terms."""
    who = require_actor(actor)
    issued = parse_iso_date(issued_on, "issued_on")
    stamp = utc_now_iso()
    with store.transaction() as conn:
        row = invoice_row(conn, invoice_ref)
        check_transition(INVOICE_TRANSITIONS, "invoice", str(row["status"]), "issued")
        if int(str(row["total_cents"])) < 0:
            raise ConflictError(
                "invoice total must not be negative to issue",
                detail=f"{invoice_ref} total {row['total_cents']} cents",
            )
        stored_terms = row["terms_days"]
        terms = resolve_terms_days(
            conn, terms_days if terms_days is not None else (
                int(str(stored_terms)) if stored_terms is not None else None
            ),
        )
        due = due_date(issued, terms)
        conn.execute(
            "UPDATE invoices SET status = 'issued', issued_on = ?, due_on = ?,"
            " terms_days = ?, updated_at = ?, updated_by = ? WHERE id = ?",
            (issued, due, terms, stamp, who, row["id"]),
        )
        audit(
            conn, who, "invoice.issue", "invoice", invoice_ref,
            {"issued_on": issued, "due_on": due, "terms_days": terms,
             "total_cents": row["total_cents"]},
            stamp,
        )
        return view_conn(conn, invoice_row(conn, invoice_ref))
