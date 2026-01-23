"""Breeding & foaling: public facade over the breeding modules.

Implementation lives in the ``breeding_*`` modules; see
``docs/breeding.md``.
"""

from __future__ import annotations

from hoofline.breeding_coverings import (
    book_covering,
    cancel_covering,
    complete_covering,
    get_covering,
    list_coverings,
)
from hoofline.breeding_foaling import get_foaling, list_foalings, record_foaling
from hoofline.breeding_pregnancy import get_check, list_checks, record_check
from hoofline.breeding_profiles import (
    add_profile,
    get_profile,
    list_profiles,
    set_profile_status,
    set_profile_terms,
)
from hoofline.breeding_registration import (
    confirm_registration,
    get_registration,
    list_registrations,
    register_foal,
    reject_registration,
    withdraw_registration,
)
from hoofline.breeding_report import (
    breeding_health,
    breeding_metrics,
    breeding_tables_present,
    due_report,
    season_report,
)
from hoofline.schema.breeding_migrations import (
    ASSISTANCE_KINDS,
    CHECK_METHODS,
    CHECK_RESULTS,
    COVERING_METHODS,
    COVERING_STATUSES,
    FOAL_SEXES,
    FOALING_OUTCOMES,
    PROFILE_ROLES,
    PROFILE_STATUSES,
    REGISTRATION_STATUSES,
)

# Facade: every imported name above is the public surface.
__all__ = sorted(name for name in globals() if not name.startswith("_"))
