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
            "status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN "
            "('draft', 'open', 'closed', 'running', 'finished', 'cancelled')), "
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
)
