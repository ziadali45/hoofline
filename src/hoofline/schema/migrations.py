"""Migration registry and runner (see package docstring for blocks)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from hoofline.errors import StorageError
from hoofline.records import utc_now_iso
from hoofline.store import Store


@dataclass(frozen=True)
class Migration:
    """One immutable, numbered schema step."""

    version: int
    name: str
    statements: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.version < 1:
            raise StorageError("migration version must be positive", detail=str(self.version))
        if not self.name.strip() or not self.statements:
            raise StorageError("migration needs a name and statements", detail=self.name)

    @property
    def checksum(self) -> str:
        joined = "\n".join(statement.strip() for statement in self.statements)
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()


_META = (
    "created_at TEXT NOT NULL, created_by TEXT NOT NULL, "
    "updated_at TEXT NOT NULL, updated_by TEXT NOT NULL"
)
_ROLES = "'owner', 'manager', 'staff', 'instructor', 'viewer'"


def _table(name: str, columns: str, *indexes: str) -> tuple[str, ...]:
    return (f"CREATE TABLE {name} ({columns})", *indexes)


def _in(column: str, values: tuple[str, ...]) -> str:
    """``CHECK (column IN (...))`` for an enum column, written once."""
    listed = ", ".join(f"'{value}'" for value in values)
    return f"CHECK ({column} IN ({listed}))"


def _fk(column: str, table: str) -> str:
    """A non-null foreign-key column definition, written once."""
    return f"{column} INTEGER NOT NULL REFERENCES {table} (id), "


def _index(name: str, table: str, columns: str, *, unique: bool = False, where: str = "") -> str:
    """One CREATE INDEX statement; ``where`` adds a partial predicate."""
    kind = "UNIQUE INDEX" if unique else "INDEX"
    tail = f" WHERE {where}" if where else ""
    return f"CREATE {kind} {name} ON {table} ({columns}){tail}"


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        1,
        "users",
        _table(
            "users",
            "id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL, "
            f"role TEXT NOT NULL CHECK (role IN ({_ROLES})), "
            "is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)), " + _META,
            "CREATE INDEX idx_users_role ON users (role, is_active)",
        ),
    ),
    Migration(
        2,
        "audit_log",
        _table(
            "audit_log",
            "id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, "
            "entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, "
            "detail_json TEXT NOT NULL DEFAULT '{}', prev_hash TEXT NOT NULL, "
            "entry_hash TEXT NOT NULL UNIQUE",
            "CREATE INDEX idx_audit_entity ON audit_log (entity_type, entity_id, id)",
            "CREATE INDEX idx_audit_actor ON audit_log (actor, id)",
        ),
    ),
    Migration(
        3,
        "settings",
        _table(
            "settings",
            "key TEXT PRIMARY KEY, value TEXT NOT NULL, "
            "updated_at TEXT NOT NULL, updated_by TEXT NOT NULL",
        ),
    ),
    Migration(
        10,
        "owners",
        _table(
            "owners",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "kind TEXT NOT NULL CHECK (kind IN ('person', 'business')), "
            "display_name TEXT NOT NULL, legal_name TEXT, email TEXT, phone TEXT, "
            "status TEXT NOT NULL CHECK (status IN "
            "('prospect', 'active', 'suspended', 'archived')), " + _META + ", "
            "CHECK ((kind = 'business' AND legal_name IS NOT NULL) OR "
            "(kind = 'person' AND legal_name IS NULL))",
            "CREATE UNIQUE INDEX idx_owners_email ON owners (email) WHERE email IS NOT NULL",
            "CREATE INDEX idx_owners_status ON owners (status, display_name)",
            "CREATE INDEX idx_owners_kind ON owners (kind, status)",
        ),
    ),
    Migration(
        11,
        "owner_contacts",
        _table(
            "owner_contacts",
            "id INTEGER PRIMARY KEY, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "channel TEXT NOT NULL CHECK (channel IN ('email', 'phone')), "
            "value TEXT NOT NULL, label TEXT, "
            "is_primary INTEGER NOT NULL CHECK (is_primary IN (0, 1)), "
            "verified_at TEXT, " + _META + ", "
            "UNIQUE (owner_id, channel, value)",
            "CREATE UNIQUE INDEX idx_contacts_primary ON owner_contacts "
            "(owner_id, channel) WHERE is_primary = 1",
            "CREATE INDEX idx_contacts_owner ON owner_contacts (owner_id, channel)",
            "CREATE INDEX idx_contacts_value ON owner_contacts (channel, value)",
        ),
    ),
    Migration(
        12,
        "owner_addresses",
        _table(
            "owner_addresses",
            "id INTEGER PRIMARY KEY, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "label TEXT NOT NULL CHECK (label IN ('home', 'billing', 'yard', 'other')), "
            "line1 TEXT NOT NULL, line2 TEXT, city TEXT NOT NULL, region TEXT, "
            "postcode TEXT NOT NULL, country TEXT NOT NULL "
            "CHECK (length(country) = 2), " + _META,
            "CREATE INDEX idx_addresses_owner ON owner_addresses (owner_id, label)",
            "CREATE INDEX idx_addresses_postcode ON owner_addresses (country, postcode)",
        ),
    ),
    Migration(
        13,
        "emergency_contacts",
        _table(
            "emergency_contacts",
            "id INTEGER PRIMARY KEY, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "name TEXT NOT NULL, relation TEXT NOT NULL, phone TEXT NOT NULL, "
            "priority INTEGER NOT NULL CHECK (priority >= 1), " + _META + ", "
            "UNIQUE (owner_id, priority)",
            "CREATE INDEX idx_emergency_owner ON emergency_contacts (owner_id, priority)",
        ),
    ),
    Migration(
        14,
        "owner_notes",
        _table(
            "owner_notes",
            "id INTEGER PRIMARY KEY, "
            "owner_id INTEGER NOT NULL REFERENCES owners (id), "
            "body TEXT NOT NULL, "
            "pinned INTEGER NOT NULL CHECK (pinned IN (0, 1)), " + _META,
            "CREATE INDEX idx_notes_owner ON owner_notes (owner_id, pinned DESC, id DESC)",
        ),
    ),
    # Horses block 15-19. owner_id (migration 16) is a plain integer
    # with no foreign key to owners(id): the blocks were built in
    # parallel, and adding that constraint needs a later migration.
    # Until then the service validates owner ids as positive integers
    # and never invents an owner row.
    Migration(
        15,
        "horses",
        _table(
            "horses",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "breed TEXT NOT NULL, "
            "sex TEXT NOT NULL CHECK (sex IN ('mare', 'gelding', 'stallion')), "
            "birth_date TEXT NOT NULL, colour TEXT NOT NULL, "
            "height_cm INTEGER NOT NULL CHECK (height_cm BETWEEN 80 AND 220), "
            "status TEXT NOT NULL CHECK (status IN "
            "('expected', 'resident', 'away', 'retired', 'deceased')), "
            "deceased_on TEXT, deceased_note TEXT, " + _META,
            "CREATE INDEX idx_horses_status ON horses (status, name)",
            "CREATE INDEX idx_horses_name ON horses (name, id)",
        ),
    ),
    Migration(
        16,
        "horse_owners",
        _table(
            "horse_owners",
            "horse_id INTEGER NOT NULL REFERENCES horses(id), "
            "owner_id INTEGER NOT NULL CHECK (owner_id > 0), "
            "share_bp INTEGER NOT NULL CHECK (share_bp BETWEEN 1 AND 10000), "
            "is_primary INTEGER NOT NULL CHECK (is_primary IN (0, 1)), " + _META + ", "
            "PRIMARY KEY (horse_id, owner_id)",
            "CREATE UNIQUE INDEX idx_horse_owners_primary ON horse_owners (horse_id) "
            "WHERE is_primary = 1",
            "CREATE INDEX idx_horse_owners_owner ON horse_owners (owner_id, horse_id)",
        ),
    ),
    Migration(
        17,
        "passports",
        _table(
            "passports",
            "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL UNIQUE REFERENCES horses(id), "
            "number TEXT NOT NULL, issuer TEXT NOT NULL, issued_on TEXT NOT NULL, "
            "expires_on TEXT NOT NULL, "
            "microchip TEXT NOT NULL UNIQUE CHECK (length(microchip) = 15), " + _META + ", "
            "UNIQUE (issuer, number), CHECK (expires_on >= issued_on)",
            "CREATE INDEX idx_passports_expiry ON passports (expires_on, horse_id)",
        ),
    ),
    Migration(
        18,
        "horse_measurements",
        _table(
            "horse_measurements",
            "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL REFERENCES horses(id), "
            "measured_on TEXT NOT NULL, "
            "weight_kg_x10 INTEGER NOT NULL CHECK (weight_kg_x10 BETWEEN 500 AND 20000), "
            "condition_score INTEGER NOT NULL CHECK (condition_score BETWEEN 1 AND 9), " + _META,
            "CREATE INDEX idx_measurements_horse ON horse_measurements "
            "(horse_id, measured_on DESC, id DESC)",
        ),
    ),
    Migration(
        19,
        "horse_notes_flags",
        (
            *_table(
                "horse_notes",
                "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL REFERENCES horses(id), "
                "body TEXT NOT NULL, pinned INTEGER NOT NULL CHECK (pinned IN (0, 1)), " + _META,
                "CREATE INDEX idx_horse_notes ON horse_notes (horse_id, pinned DESC, id DESC)",
            ),
            *_table(
                "horse_flags",
                "id INTEGER PRIMARY KEY, horse_id INTEGER NOT NULL REFERENCES horses(id), "
                "kind TEXT NOT NULL CHECK (kind IN "
                "('isolation', 'medical', 'behaviour', 'feeding', 'other')), "
                "detail TEXT NOT NULL, is_active INTEGER NOT NULL CHECK (is_active IN (0, 1)), "
                "cleared_at TEXT, cleared_by TEXT, " + _META,
                "CREATE INDEX idx_horse_flags ON horse_flags (horse_id, is_active, kind)",
            ),
        ),
    ),
    # Yard block 20-24. horse_id columns are plain integers with no
    # foreign key: the horses block (15-19) was built in parallel, so
    # no FK was declared. Services validate horse_id > 0; a later
    # migration can add FKs. See docs/yard.md.
    Migration(
        20,
        "boxes",
        _table(
            "boxes",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, barn TEXT NOT NULL, "
            "name TEXT NOT NULL, size_m2_x10 INTEGER NOT NULL "
            "CHECK (size_m2_x10 BETWEEN 50 AND 1000), "
            "kind TEXT NOT NULL CHECK (kind IN ('standard', 'foaling', 'isolation')), "
            "status TEXT NOT NULL DEFAULT 'available' "
            "CHECK (status IN ('available', 'maintenance', 'retired')), "
            + _META
            + ", UNIQUE (barn, name)",
            "CREATE INDEX idx_boxes_status ON boxes (status, kind)",
            "CREATE INDEX idx_boxes_barn ON boxes (barn, name)",
        ),
    ),
    Migration(
        21,
        "paddocks",
        _table(
            "paddocks",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL UNIQUE, "
            "area_m2 INTEGER NOT NULL CHECK (area_m2 BETWEEN 100 AND 1000000), "
            "capacity_horses INTEGER NOT NULL CHECK (capacity_horses BETWEEN 1 AND 100), "
            "surface TEXT NOT NULL "
            "CHECK (surface IN ('grass', 'sand', 'woodchip', 'all_weather')), "
            "status TEXT NOT NULL DEFAULT 'open' "
            "CHECK (status IN ('open', 'resting', 'retired')), " + _META,
            "CREATE INDEX idx_paddocks_status ON paddocks (status, name)",
        ),
    ),
    Migration(
        22,
        "box_assignments",
        _table(
            "box_assignments",
            "id INTEGER PRIMARY KEY, "
            "box_id INTEGER NOT NULL REFERENCES boxes (id), "
            "horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
            "from_date TEXT NOT NULL, to_date TEXT, "
            "horse_isolation INTEGER NOT NULL DEFAULT 0 "
            "CHECK (horse_isolation IN (0, 1)), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'ended')), "
            + _META
            + ", CHECK (to_date IS NULL OR to_date > from_date)",
            "CREATE INDEX idx_assign_box ON box_assignments (box_id, from_date, to_date)",
            "CREATE INDEX idx_assign_horse ON box_assignments (horse_id, from_date, to_date)",
        ),
    ),
    Migration(
        23,
        "turnout_groups",
        (
            "CREATE TABLE turnout_groups (id INTEGER PRIMARY KEY, "
            "name TEXT NOT NULL UNIQUE, "
            "paddock_id INTEGER NOT NULL REFERENCES paddocks (id), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'archived')), " + _META + ")",
            "CREATE TABLE turnout_group_members ("
            "group_id INTEGER NOT NULL REFERENCES turnout_groups (id), "
            "horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
            "added_at TEXT NOT NULL, added_by TEXT NOT NULL, "
            "PRIMARY KEY (group_id, horse_id))",
            "CREATE INDEX idx_groups_paddock ON turnout_groups (paddock_id, status)",
            "CREATE INDEX idx_members_horse ON turnout_group_members (horse_id, group_id)",
        ),
    ),
    Migration(
        24,
        "turnout_sessions",
        (
            "CREATE TABLE turnout_sessions (id INTEGER PRIMARY KEY, "
            "group_id INTEGER NOT NULL REFERENCES turnout_groups (id), "
            "yard_date TEXT NOT NULL, out_at TEXT NOT NULL, in_at TEXT, "
            "status TEXT NOT NULL DEFAULT 'out' "
            "CHECK (status IN ('out', 'in')), "
            + _META
            + ", CHECK (in_at IS NULL OR in_at > out_at))",
            "CREATE TABLE turnout_session_horses ("
            "session_id INTEGER NOT NULL REFERENCES turnout_sessions (id), "
            "horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
            "PRIMARY KEY (session_id, horse_id))",
            "CREATE INDEX idx_sessions_group ON turnout_sessions (group_id, yard_date)",
            "CREATE INDEX idx_sessions_date ON turnout_sessions (yard_date, status)",
            "CREATE INDEX idx_session_horses ON turnout_session_horses (horse_id, session_id)",
        ),
    ),
    # Livery block 25-29. Owners (10-14) and horses (15-19) are on
    # main, so contracts carry real foreign keys to both. The block
    # sits before feed (35-39) to keep versions ascending; databases
    # that already applied 35-39 simply pick these up as pending.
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
    # Feed stock block 35-39. horse_id/plan_id columns are plain
    # integers with no foreign key: the horses block (15-19) was
    # built in parallel. A later migration can add FKs.
    Migration(
        35,
        "stock_items",
        _table(
            "stock_items",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, "
            "kind TEXT NOT NULL CHECK (kind IN ('feed', 'hay', 'bedding', 'supplement')), "
            "unit TEXT NOT NULL CHECK (unit IN ('kg', 'bale', 'bag', 'scoop')), "
            "reorder_level_x100 INTEGER NOT NULL CHECK (reorder_level_x100 >= 0), "
            "avg_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (avg_cost_cents >= 0), "
            "status TEXT NOT NULL DEFAULT 'active' "
            "CHECK (status IN ('active', 'discontinued')), " + _META,
            "CREATE UNIQUE INDEX idx_stock_items_name_kind ON stock_items (name, kind)",
            "CREATE INDEX idx_stock_items_status ON stock_items (status, kind, name)",
        ),
    ),
    Migration(
        36,
        "stock_movements",
        _table(
            "stock_movements",
            "id INTEGER PRIMARY KEY, "
            "item_id INTEGER NOT NULL REFERENCES stock_items (id), "
            "kind TEXT NOT NULL "
            "CHECK (kind IN ('receipt', 'issue', 'waste', 'adjustment')), "
            "qty_x100 INTEGER NOT NULL CHECK (qty_x100 != 0), "
            "unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0), "
            "at TEXT NOT NULL, actor TEXT NOT NULL, note TEXT, "
            "horse_id INTEGER CHECK (horse_id IS NULL OR horse_id > 0), "
            "plan_id INTEGER CHECK (plan_id IS NULL OR plan_id > 0), "
            "issue_date TEXT",
            "CREATE INDEX idx_stock_movements_item ON stock_movements (item_id, id)",
            "CREATE INDEX idx_stock_movements_at ON stock_movements (at, kind)",
            "CREATE UNIQUE INDEX idx_stock_movements_daily_issue "
            "ON stock_movements (plan_id, issue_date, item_id) "
            "WHERE kind = 'issue' AND plan_id IS NOT NULL AND issue_date IS NOT NULL",
        ),
    ),
    Migration(
        37,
        "feed_plans",
        _table(
            "feed_plans",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "horse_id INTEGER NOT NULL CHECK (horse_id > 0), "
            "effective_from TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft' "
            "CHECK (status IN ('draft', 'active', 'superseded')), " + _META,
            "CREATE UNIQUE INDEX idx_feed_plans_one_active "
            "ON feed_plans (horse_id) WHERE status = 'active'",
            "CREATE INDEX idx_feed_plans_horse ON feed_plans (horse_id, status, effective_from)",
        ),
    ),
    Migration(
        38,
        "feed_plan_items",
        _table(
            "feed_plan_items",
            "plan_id INTEGER NOT NULL REFERENCES feed_plans (id), "
            "item_id INTEGER NOT NULL REFERENCES stock_items (id), "
            "qty_per_day_x100 INTEGER NOT NULL CHECK (qty_per_day_x100 > 0), "
            "meals_per_day INTEGER NOT NULL CHECK (meals_per_day BETWEEN 1 AND 12), "
            "PRIMARY KEY (plan_id, item_id)",
            "CREATE INDEX idx_feed_plan_items_item ON feed_plan_items (item_id, plan_id)",
        ),
    ),
    Migration(
        39,
        "stock_counts",
        _table(
            "stock_counts",
            "id INTEGER PRIMARY KEY, "
            "item_id INTEGER NOT NULL REFERENCES stock_items (id), "
            "counted_qty_x100 INTEGER NOT NULL CHECK (counted_qty_x100 >= 0), "
            "expected_qty_x100 INTEGER NOT NULL CHECK (expected_qty_x100 >= 0), "
            "variance_x100 INTEGER NOT NULL, at TEXT NOT NULL, "
            "actor TEXT NOT NULL, note TEXT",
            "CREATE INDEX idx_stock_counts_item ON stock_counts (item_id, id)",
            "CREATE INDEX idx_stock_counts_at ON stock_counts (at, actor)",
        ),
    ),
)

SCHEMA_VERSION = MIGRATIONS[-1].version

_REGISTRY_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, "
    "name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TEXT NOT NULL)"
)


def _applied(store: Store) -> dict[int, str]:
    store.conn.execute(_REGISTRY_DDL)
    rows = store.query("SELECT version, checksum FROM schema_migrations ORDER BY version")
    return {int(str(row["version"])): str(row["checksum"]) for row in rows}


def current_version(store: Store) -> int:
    """Highest applied migration version, or 0 on a fresh database."""
    applied = _applied(store)
    return max(applied) if applied else 0


def apply_migrations(store: Store) -> list[int]:
    """Apply pending migrations in order; returns versions applied now.

    Already-applied migrations are checksum-verified: editing a
    shipped migration is a storage error, never a silent re-run.
    Each migration commits atomically with its registry row.
    """
    versions = [migration.version for migration in MIGRATIONS]
    if versions != sorted(set(versions)):
        raise StorageError("migration versions must be unique and ascending")
    applied = _applied(store)
    known = {migration.version: migration for migration in MIGRATIONS}
    for version, checksum in applied.items():
        migration = known.get(version)
        if migration is None:
            raise StorageError("database has unknown migration", detail=str(version))
        if migration.checksum != checksum:
            raise StorageError("migration checksum drift", detail=migration.name)
    done: list[int] = []
    for migration in MIGRATIONS:
        if migration.version in applied:
            continue
        with store.transaction() as conn:
            for statement in migration.statements:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, checksum, applied_at)"
                " VALUES (?, ?, ?, ?)",
                (migration.version, migration.name, migration.checksum, utc_now_iso()),
            )
        done.append(migration.version)
    return done
