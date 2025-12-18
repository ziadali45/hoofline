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

from hoofline.schema.base import _META, Migration, _table, enum_check, index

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

BREEDING_MIGRATIONS: tuple[Migration, ...] = (
