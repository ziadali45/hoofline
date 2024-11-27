"""Pricing/billing migrations 30-34 (see docs/billing.md).

Split from the registry module so each file stays small; the
registry splices ``BILLING_MIGRATIONS`` in version order. Statement
text is unchanged by the move, so checksums are stable.
"""

from __future__ import annotations

from hoofline.schema.base import META as _META
from hoofline.schema.base import Migration
from hoofline.schema.base import table_ddl as _table

BILLING_MIGRATIONS: tuple[Migration, ...] = (
    # Billing block 30-34. contract_id columns are plain integers
    # with no foreign key: livery contracts (25-29) are built in
    # parallel, so no contracts table exists here yet. Services
    # validate contract_id > 0 and never invent a contract row; a
    # later migration can add the FK. See docs/billing.md.
    Migration(
        30,
        "price_list",
        _table(
            "price_list",
            "id INTEGER PRIMARY KEY, code TEXT NOT NULL, description TEXT NOT NULL, "
            "unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0), "
            "tax_bp INTEGER NOT NULL CHECK (tax_bp BETWEEN 0 AND 10000), "
            "active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)), "
            "effective_from TEXT NOT NULL, " + _META + ", UNIQUE (code, effective_from)",
            "CREATE INDEX idx_price_code ON price_list (code, effective_from DESC)",
            "CREATE INDEX idx_price_active ON price_list (active, code)",
        ),
    ),
    Migration(
        31,
        "invoices",
        _table(
            "invoices",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "contract_id INTEGER CHECK (contract_id IS NULL OR contract_id > 0), "
            "kind TEXT NOT NULL CHECK (kind IN ('livery', 'manual', 'late_fee')), "
            "period_start TEXT NOT NULL, period_end TEXT NOT NULL, "
            "issued_on TEXT, due_on TEXT, terms_days INTEGER "
            "CHECK (terms_days IS NULL OR terms_days BETWEEN 0 AND 365), "
            "status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN "
            "('draft', 'issued', 'part_paid', 'paid', 'overdue', 'void')), "
            "subtotal_cents INTEGER NOT NULL DEFAULT 0, "
            "tax_cents INTEGER NOT NULL DEFAULT 0, "
            "total_cents INTEGER NOT NULL DEFAULT 0, "
            "paid_cents INTEGER NOT NULL DEFAULT 0 CHECK (paid_cents >= 0), "
            "credited_cents INTEGER NOT NULL DEFAULT 0 CHECK (credited_cents >= 0), "
            "generation_key TEXT UNIQUE, "
            "source_invoice_id INTEGER REFERENCES invoices (id), "
            "void_reason TEXT, " + _META + ", CHECK (period_end > period_start), "
            "CHECK (total_cents = subtotal_cents + tax_cents), "
            "CHECK (paid_cents + credited_cents <= total_cents OR total_cents < 0)",
            "CREATE INDEX idx_invoices_owner ON invoices (owner_id, status, due_on)",
            "CREATE INDEX idx_invoices_status_due ON invoices (status, due_on)",
            "CREATE INDEX idx_invoices_contract ON invoices (contract_id, period_start)",
        ),
    ),
    Migration(
        32,
        "invoice_lines",
        _table(
            "invoice_lines",
            "id INTEGER PRIMARY KEY, "
            "invoice_id INTEGER NOT NULL REFERENCES invoices (id), "
            "code TEXT NOT NULL, description TEXT NOT NULL, "
            "qty_x100 INTEGER NOT NULL CHECK (qty_x100 != 0), "
            "unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0), "
            "discount_bp INTEGER NOT NULL DEFAULT 0 "
            "CHECK (discount_bp BETWEEN 0 AND 10000), "
            "discount_cents INTEGER NOT NULL DEFAULT 0, "
            "tax_bp INTEGER NOT NULL CHECK (tax_bp BETWEEN 0 AND 10000), "
            "amount_cents INTEGER NOT NULL, tax_cents INTEGER NOT NULL, "
            "contract_id INTEGER CHECK (contract_id IS NULL OR contract_id > 0), " + _META,
            "CREATE INDEX idx_invoice_lines_invoice ON invoice_lines (invoice_id, id)",
            "CREATE INDEX idx_invoice_lines_code ON invoice_lines (code, invoice_id)",
        ),
    ),
    Migration(
        33,
        "payments",
        _table(
            "payments",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "invoice_id INTEGER NOT NULL REFERENCES invoices (id), "
            "amount_cents INTEGER NOT NULL CHECK (amount_cents > 0), "
            "method TEXT NOT NULL "
            "CHECK (method IN ('cash', 'card', 'transfer', 'cheque')), "
            "received_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'recorded' "
            "CHECK (status IN ('recorded', 'cleared', 'bounced')), "
            "cleared_on TEXT, bounced_on TEXT, bounce_reason TEXT, " + _META + ", "
            "CHECK (cleared_on IS NULL OR cleared_on >= received_on), "
            "CHECK (bounced_on IS NULL OR cleared_on IS NOT NULL)",
            "CREATE INDEX idx_payments_invoice ON payments (invoice_id, status)",
            "CREATE INDEX idx_payments_received ON payments (received_on, method)",
        ),
    ),
    Migration(
        34,
        "credit_notes",
        (
            *_table(
                "credit_notes",
                "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
                "owner_id INTEGER NOT NULL REFERENCES owners (id), "
                "invoice_id INTEGER REFERENCES invoices (id), "
                "amount_cents INTEGER NOT NULL CHECK (amount_cents > 0), "
                "applied_cents INTEGER NOT NULL DEFAULT 0 "
                "CHECK (applied_cents BETWEEN 0 AND amount_cents), "
                "reason TEXT NOT NULL, issued_on TEXT NOT NULL, "
                "status TEXT NOT NULL DEFAULT 'issued' "
                "CHECK (status IN ('issued', 'applied')), " + _META,
                "CREATE INDEX idx_credits_owner ON credit_notes (owner_id, status)",
                "CREATE INDEX idx_credits_invoice ON credit_notes (invoice_id)",
            ),
            *_table(
                "credit_allocations",
                "id INTEGER PRIMARY KEY, "
                "credit_id INTEGER NOT NULL REFERENCES credit_notes (id), "
                "invoice_id INTEGER NOT NULL REFERENCES invoices (id), "
                "amount_cents INTEGER NOT NULL CHECK (amount_cents > 0), "
                "applied_on TEXT NOT NULL, actor TEXT NOT NULL, "
                "created_at TEXT NOT NULL",
                "CREATE INDEX idx_credit_alloc_credit ON credit_allocations (credit_id, id)",
                "CREATE INDEX idx_credit_alloc_invoice ON credit_allocations (invoice_id, id)",
            ),
        ),
    ),
)
