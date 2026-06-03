"""Breeding & foaling migrations 110-114 (depth group G20).

Profiles (``BPR-``) enrol one mare or stallion; coverings
(``COV-``) book a mare to a stallion and snapshot the stud fee;
pregnancy checks (``PCK-``) append results to a completed
covering, pinning expected foaling at covering + 340 days;
foalings (``FOL-``) record outcome and assistance; foal
registrations (``FGR-``) link a live foal to its horse record,
dam, sire, and registry. Money is integer USD cents, dates are
``YYYY-MM-DD``, timestamps UTC ISO with ``Z``. See
``docs/breeding.md``.
"""

from __future__ import annotations

from hoofline.schema.base import _META, Migration, _table, enum_check, fk, index

# Enum tuples are the single source for the DDL CHECKs below and
# for breeding_common's service-layer validation.
PROFILE_ROLES = ("mare", "stallion")
PROFILE_STATUSES = ("active", "resting", "retired")
COVERING_METHODS = ("natural", "ai_fresh", "ai_frozen", "embryo_transfer")
COVERING_STATUSES = ("booked", "completed", "cancelled")
CHECK_METHODS = ("ultrasound", "palpation", "blood", "urine")
CHECK_RESULTS = ("in_foal", "not_in_foal", "inconclusive", "lost")
FOALING_OUTCOMES = ("live", "stillborn", "aborted", "mixed")
ASSISTANCE_KINDS = ("unassisted", "assisted", "veterinary", "caesarean")
FOAL_SEXES = ("colt", "filly")
REGISTRATION_STATUSES = ("pending", "registered", "rejected", "withdrawn")


def _enum(column: str, values: tuple[str, ...], default: str | None = None) -> str:
    """One NOT NULL enum column definition with its CHECK, once."""
    fallback = f"DEFAULT '{default}' " if default else ""
    return f"{column} TEXT NOT NULL {fallback}" + enum_check(column, values) + ", "


BREEDING_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        110,
        "breeding_profiles",
        _table(
            "breeding_profiles",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            "horse_id INTEGER NOT NULL UNIQUE REFERENCES horses (id), "
            + _enum("role", PROFILE_ROLES)
            + _enum("status", PROFILE_STATUSES, "active")
            + "stud_fee_cents INTEGER NOT NULL DEFAULT 0 CHECK (stud_fee_cents >= 0), "
            "season_cap INTEGER CHECK (season_cap IS NULL "
            "OR season_cap BETWEEN 1 AND 500), "
            "available_from TEXT, available_to TEXT, status_note TEXT, " + _META + ", "
            "CHECK (role = 'stallion' OR stud_fee_cents = 0), "
            "CHECK (role = 'stallion' OR season_cap IS NULL), "
            "CHECK (available_from IS NULL OR available_to IS NULL "
            "OR available_to >= available_from), "
            "CHECK (status = 'active' OR status_note IS NOT NULL)",
            index("idx_breeding_profiles_status", "breeding_profiles", "status, role, horse_id"),
            index(
                "idx_breeding_profiles_window",
                "breeding_profiles",
                "available_from, available_to, status",
            ),
        ),
    ),
    Migration(
        111,
        "coverings",
        _table(
            "coverings",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + fk("mare_id", "horses")
            + fk("stallion_id", "horses")
            + _enum("method", COVERING_METHODS)
            + _enum("status", COVERING_STATUSES, "booked")
            + "covering_on TEXT NOT NULL, "
            "fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0), "
            "notes TEXT, cancel_reason TEXT, " + _META + ", "
            "CHECK (mare_id != stallion_id), "
            "CHECK ((status = 'cancelled') = (cancel_reason IS NOT NULL))",
            index(
                "idx_coverings_mare_booked",
                "coverings",
                "mare_id",
                unique=True,
                where="status = 'booked'",
            ),
            index(
                "idx_coverings_pair_day",
                "coverings",
                "mare_id, stallion_id, covering_on, method",
                unique=True,
                where="status != 'cancelled'",
            ),
            index("idx_coverings_mare", "coverings", "mare_id, status, covering_on"),
            index("idx_coverings_stallion", "coverings", "stallion_id, status, covering_on"),
            index("idx_coverings_due", "coverings", "status, covering_on, mare_id"),
        ),
    ),
    Migration(
        112,
        "pregnancy_checks",
        _table(
            "pregnancy_checks",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + fk("covering_id", "coverings")
            + fk("mare_id", "horses")
            + "checked_on TEXT NOT NULL, "
            + _enum("method", CHECK_METHODS)
            + _enum("result", CHECK_RESULTS)
            + "expected_foaling_on TEXT, next_check_on TEXT, note TEXT, "
            + _META
            + ", "
            "CHECK ((result = 'in_foal') = (expected_foaling_on IS NOT NULL)), "
            "CHECK (expected_foaling_on IS NULL "
            "OR expected_foaling_on > checked_on), "
            "CHECK (next_check_on IS NULL OR next_check_on > checked_on), "
            "UNIQUE (covering_id, checked_on, method)",
            index(
                "idx_pregnancy_checks_covering", "pregnancy_checks", "covering_id, checked_on, id"
            ),
            index("idx_pregnancy_checks_mare", "pregnancy_checks", "mare_id, result, checked_on"),
            index(
                "idx_pregnancy_checks_due",
                "pregnancy_checks",
                "expected_foaling_on, result, mare_id",
            ),
            index(
                "idx_pregnancy_checks_next",
                "pregnancy_checks",
                "next_check_on, result, covering_id",
            ),
        ),
    ),
    Migration(
        113,
        "foalings",
        _table(
            "foalings",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + fk("mare_id", "horses")
            + "covering_id INTEGER REFERENCES coverings (id), "
            + "foaled_on TEXT NOT NULL, "
            + _enum("outcome", FOALING_OUTCOMES)
            + "foal_count INTEGER NOT NULL DEFAULT 1 "
            "CHECK (foal_count BETWEEN 1 AND 2), "
            + _enum("assistance", ASSISTANCE_KINDS)
            + "attendant TEXT NOT NULL, complications TEXT, "
            + _META
            + ", "
            "CHECK (outcome != 'mixed' OR foal_count = 2), "
            "CHECK ((outcome = 'live' AND assistance IN ('unassisted', 'assisted')) "
            "OR complications IS NOT NULL)",
            index(
                "idx_foalings_covering",
                "foalings",
                "covering_id",
                unique=True,
                where="covering_id IS NOT NULL",
            ),
            index("idx_foalings_mare", "foalings", "mare_id, foaled_on, id"),
            index("idx_foalings_outcome", "foalings", "outcome, foaled_on, mare_id"),
        ),
    ),
    Migration(
        114,
        "foal_registrations",
        _table(
            "foal_registrations",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + fk("foaling_id", "foalings")
            + "horse_id INTEGER NOT NULL UNIQUE REFERENCES horses (id), "
            + fk("dam_id", "horses")
            + "sire_id INTEGER REFERENCES horses (id), "
            + "registry TEXT NOT NULL, registration_number TEXT, "
            + _enum("status", REGISTRATION_STATUSES, "pending")
            + "fee_cents INTEGER NOT NULL CHECK (fee_cents >= 0), "
            "registered_on TEXT, decision_note TEXT, " + _META + ", "
            "CHECK ((status = 'registered') "
            "= (registration_number IS NOT NULL)), "
            "CHECK ((status = 'registered') = (registered_on IS NOT NULL)), "
            "CHECK ((status IN ('rejected', 'withdrawn')) "
            "= (decision_note IS NOT NULL))",
            index(
                "idx_foal_reg_number",
                "foal_registrations",
                "registry, registration_number",
                unique=True,
                where="registration_number IS NOT NULL",
            ),
            index("idx_foal_reg_foaling", "foal_registrations", "foaling_id, status, id"),
            index("idx_foal_reg_registry", "foal_registrations", "registry, status, registered_on"),
            index("idx_foal_reg_parents", "foal_registrations", "dam_id, sire_id, status"),
        ),
    ),
)
