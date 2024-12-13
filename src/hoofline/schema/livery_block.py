"""Livery contracts schema block, migrations 25-29.

Owners (10-14) and horses (15-19) are on main, so contracts carry
real foreign keys to both. The block sits before feed (35-39) in
the registry to keep versions ascending; databases that already
applied 35-39 simply pick these up as pending.
"""

from __future__ import annotations

from hoofline.schema.base import META as _META
from hoofline.schema.base import Migration
from hoofline.schema.base import enum_check as _in
from hoofline.schema.base import fk as _fk
from hoofline.schema.base import index as _index
from hoofline.schema.base import table as _table

LIVERY_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        25,
        "contracts",
        _table(
            "contracts",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + _fk("horse_id", "horses")
            + _fk("owner_id", "owners")
            + "package TEXT NOT NULL "
            + _in("package", ("full", "part", "grass", "retirement", "rehab"))
            + ", monthly_cents INTEGER NOT NULL CHECK (monthly_cents > 0), "
            "starts_on TEXT NOT NULL, ends_on TEXT, "
            "notice_days INTEGER NOT NULL CHECK (notice_days BETWEEN 0 AND 365), "
            "status TEXT NOT NULL DEFAULT 'draft' "
            + _in("status", ("draft", "active", "suspended", "notice", "ended", "cancelled"))
            + ", notice_given_on TEXT, termination_on TEXT, ended_on TEXT, "
            "notice_waived INTEGER NOT NULL DEFAULT 0 "
            "CHECK (notice_waived IN (0, 1)), notice_waiver_reason TEXT, "
            + _META
            + ", CHECK (ends_on IS NULL OR ends_on > starts_on), "
            "CHECK (termination_on IS NULL OR notice_given_on IS NOT NULL), "
            "CHECK (status != 'ended' OR ended_on IS NOT NULL)",
            _index(
                "idx_contracts_one_live",
                "contracts",
                "horse_id",
                unique=True,
                where="status IN ('active', 'suspended', 'notice')",
            ),
            _index("idx_contracts_owner", "contracts", "owner_id, status"),
            _index("idx_contracts_horse", "contracts", "horse_id, status"),
            _index("idx_contracts_starts", "contracts", "starts_on, status"),
        ),
    ),
    Migration(
        26,
        "contract_services",
        _table(
            "contract_services",
            "id INTEGER PRIMARY KEY, "
            + _fk("contract_id", "contracts")
            + "code TEXT NOT NULL, description TEXT NOT NULL, "
            "qty INTEGER NOT NULL CHECK (qty BETWEEN 1 AND 1000), "
            "unit_cents INTEGER NOT NULL CHECK (unit_cents >= 0), "
            "effective_from TEXT NOT NULL, effective_to TEXT, "
            "status TEXT NOT NULL DEFAULT 'active' "
            + _in("status", ("active", "removed"))
            + ", "
            + _META
            + ", CHECK (effective_to IS NULL OR effective_to > effective_from), "
            "CHECK (status != 'removed' OR effective_to IS NOT NULL)",
            _index(
                "idx_contract_services_code",
                "contract_services",
                "contract_id, code",
                unique=True,
                where="status = 'active'",
            ),
            _index(
                "idx_contract_services_contract", "contract_services", "contract_id, status, code"
            ),
        ),
    ),
    Migration(
        27,
        "contract_changes",
        _table(
            "contract_changes",
            "id INTEGER PRIMARY KEY, "
            + _fk("contract_id", "contracts")
            + "effective_on TEXT NOT NULL, field TEXT NOT NULL "
            + _in("field", ("package", "monthly_cents", "notice_days", "ends_on"))
            + ", old_value TEXT, new_value TEXT, reason TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'pending' "
            + _in("status", ("pending", "applied", "superseded"))
            + ", applied_at TEXT, "
            + _META
            + ", CHECK (status != 'applied' OR applied_at IS NOT NULL), "
            "CHECK (old_value IS NOT NULL OR new_value IS NOT NULL)",
            _index(
                "idx_contract_changes_contract", "contract_changes", "contract_id, effective_on, id"
            ),
            _index("idx_contract_changes_pending", "contract_changes", "status, effective_on"),
        ),
    ),
    Migration(
        28,
        "deposits",
        (
            *_table(
                "deposits",
                "id INTEGER PRIMARY KEY, "
                + _fk("contract_id", "contracts")
                + "amount_cents INTEGER NOT NULL CHECK (amount_cents > 0), "
                "held_on TEXT NOT NULL, "
                "returned_cents INTEGER NOT NULL DEFAULT 0 "
                "CHECK (returned_cents >= 0), returned_on TEXT, "
                "status TEXT NOT NULL DEFAULT 'held' "
                + _in("status", ("held", "part_returned", "returned"))
                + ", "
                + _META
                + ", CHECK (returned_cents <= amount_cents), "
                "CHECK (returned_on IS NULL OR returned_on >= held_on), "
                "CHECK (status = 'held' OR returned_on IS NOT NULL)",
                _index("idx_deposits_contract", "deposits", "contract_id, status"),
            ),
            *_table(
                "deposit_deductions",
                "id INTEGER PRIMARY KEY, "
                + _fk("deposit_id", "deposits")
                + "code TEXT NOT NULL, description TEXT NOT NULL, "
                "amount_cents INTEGER NOT NULL CHECK (amount_cents > 0), "
                "deducted_on TEXT NOT NULL, " + _META,
                _index("idx_deposit_deductions_deposit", "deposit_deductions", "deposit_id, id"),
            ),
        ),
    ),
    Migration(
        29,
        "contract_documents",
        _table(
            "contract_documents",
            "id INTEGER PRIMARY KEY, "
            + _fk("contract_id", "contracts")
            + "kind TEXT NOT NULL "
            + _in("kind", ("signed_contract", "id_proof", "insurance", "other"))
            + ", title TEXT NOT NULL, location TEXT NOT NULL, "
            "sha256 TEXT CHECK (sha256 IS NULL OR length(sha256) = 64), "
            "signed_on TEXT, status TEXT NOT NULL DEFAULT 'recorded' "
            + _in("status", ("recorded", "void"))
            + ", void_reason TEXT, "
            + _META
            + ", CHECK (status != 'void' OR void_reason IS NOT NULL)",
            _index(
                "idx_contract_documents_contract", "contract_documents", "contract_id, status, kind"
            ),
        ),
    ),
)
