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

