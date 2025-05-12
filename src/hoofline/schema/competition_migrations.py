"""Competitions & entries migrations 65-69 (group 12).

Horses, owners, passports, vaccination programmes, and invoices
already exist, so every cross-block reference here is a real
foreign key from the start; no integrity-block rebuild is needed.
Money is integer USD cents, scores are integer hundredths
(``score_x100``), and refunds are integer basis points.
"""

from __future__ import annotations

from hoofline.schema.base import META as _META
from hoofline.schema.base import Migration
from hoofline.schema.base import enum_check as _enum
from hoofline.schema.base import table_ddl as _table

COMPETITION_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        65,
        "competitions",
        _table(
            "competitions",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "name TEXT NOT NULL, venue TEXT NOT NULL, "
            "starts_on TEXT NOT NULL, ends_on TEXT NOT NULL, "
            "entries_close_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft' "
            + _enum("status", ("draft", "open", "closed", "running", "finished", "cancelled"))
            + ", "
            "notes TEXT, " + _META + ", CHECK (ends_on >= starts_on), "
            "CHECK (entries_close_on <= starts_on)",
            "CREATE INDEX idx_competitions_status ON competitions (status, starts_on)",
            "CREATE INDEX idx_competitions_venue ON competitions (venue, starts_on)",
            "CREATE INDEX idx_competitions_close ON competitions (entries_close_on, status)",
        ),
    ),
    Migration(
        66,
        "competition_classes",
        _table(
            "competition_classes",
            "id INTEGER PRIMARY KEY, "
            "competition_id INTEGER NOT NULL REFERENCES competitions (id), "
            "code TEXT NOT NULL, name TEXT NOT NULL, "
            "entry_fee_cents INTEGER NOT NULL CHECK (entry_fee_cents >= 0), "
            "max_entries INTEGER NOT NULL CHECK (max_entries BETWEEN 1 AND 1000), "
            + _META
            + ", UNIQUE (competition_id, code)",
            "CREATE INDEX idx_classes_competition ON competition_classes (competition_id, code)",
        ),
    ),
    Migration(
        67,
        "competition_entries",
        _table(
            "competition_entries",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "class_id INTEGER NOT NULL REFERENCES competition_classes (id), "
            "horse_id INTEGER NOT NULL REFERENCES horses (id), "
            "rider_name TEXT NOT NULL, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "status TEXT NOT NULL DEFAULT 'entered' CHECK (status IN "
            "('entered', 'withdrawn', 'started', 'placed', 'eliminated', 'retired')), "
            "fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0), "
            "entered_on TEXT NOT NULL, withdrawn_on TEXT, "
            "refund_bp INTEGER CHECK (refund_bp IS NULL OR refund_bp BETWEEN 0 AND 10000), "
            "refund_cents INTEGER CHECK (refund_cents IS NULL OR refund_cents >= 0), "
            "withdraw_reason TEXT, " + _META + ", "
            "CHECK ((status = 'withdrawn') = (withdrawn_on IS NOT NULL)), "
            "CHECK (refund_cents IS NULL OR refund_cents <= fee_cents)",
            "CREATE UNIQUE INDEX idx_entries_live_horse ON competition_entries "
            "(class_id, horse_id) WHERE status != 'withdrawn'",
            "CREATE INDEX idx_entries_class ON competition_entries (class_id, status, id)",
            "CREATE INDEX idx_entries_horse ON competition_entries (horse_id, status)",
            "CREATE INDEX idx_entries_owner ON competition_entries (owner_id, status)",
        ),
    ),
    Migration(
        68,
        "competition_results",
        _table(
            "competition_results",
            "id INTEGER PRIMARY KEY, "
            "entry_id INTEGER NOT NULL UNIQUE REFERENCES competition_entries (id), "
            "class_id INTEGER NOT NULL REFERENCES competition_classes (id), "
            "placing INTEGER CHECK (placing IS NULL OR placing >= 1), "
            "score_x100 INTEGER CHECK (score_x100 IS NULL OR score_x100 >= 0), "
            "prize_cents INTEGER NOT NULL DEFAULT 0 CHECK (prize_cents >= 0), "
            "tied INTEGER NOT NULL DEFAULT 0 CHECK (tied IN (0, 1)), "
            "notes TEXT, " + _META + ", CHECK (tied = 0 OR placing IS NOT NULL)",
            "CREATE UNIQUE INDEX idx_results_placing ON competition_results "
            "(class_id, placing) WHERE tied = 0 AND placing BETWEEN 1 AND 6",
            "CREATE INDEX idx_results_class ON competition_results (class_id, placing, id)",
        ),
    ),
    Migration(
        69,
        "entry_fees",
        _table(
            "entry_fees",
            "id INTEGER PRIMARY KEY, "
            "entry_id INTEGER NOT NULL UNIQUE REFERENCES competition_entries (id), "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0), "
            "refund_bp INTEGER NOT NULL DEFAULT 0 CHECK (refund_bp BETWEEN 0 AND 10000), "
            "refund_cents INTEGER NOT NULL DEFAULT 0 CHECK (refund_cents >= 0), "
            "status TEXT NOT NULL DEFAULT 'pending' "
            + _enum("status", ("pending", "invoiced", "partially_refunded", "refunded", "void"))
            + ", invoice_id INTEGER REFERENCES invoices (id), "
            + _META
            + ", CHECK (refund_cents <= amount_cents), "
            "CHECK (status != 'invoiced' OR invoice_id IS NOT NULL)",
            "CREATE INDEX idx_entry_fees_owner ON entry_fees (owner_id, status)",
            "CREATE INDEX idx_entry_fees_invoice ON entry_fees (invoice_id, status)",
        ),
    ),
)
