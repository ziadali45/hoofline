"""Livery contracts: public facade over the contract modules.

Implementation lives in :mod:`hoofline.contracts` (creation and
lifecycle), :mod:`hoofline.contract_lifecycle` (notice/ending),
:mod:`hoofline.contract_extras` (services),
:mod:`hoofline.contract_changes` (dated changes),
:mod:`hoofline.contract_charge` (proration),
:mod:`hoofline.contract_deposits`, and
:mod:`hoofline.contract_documents`. See ``docs/livery.md``.
"""

from __future__ import annotations

from hoofline.contract_charge import charge_for_period
from hoofline.contract_changes import (
    apply_due_changes,
    change_contract,
    list_changes,
    prorate_monthly,
)
from hoofline.contract_common import (
    BILLABLE_STATUSES,
    LIVE_STATUSES,
    PACKAGES,
    STATUSES,
    TRANSITIONS,
)
from hoofline.contract_deposits import (
    deduct_deposit,
    get_deposit,
    hold_deposit,
    list_deposits,
    return_deposit,
)
from hoofline.contract_documents import list_documents, record_document, void_document
from hoofline.contract_extras import (
    add_service,
    list_services,
    remove_service,
    services_monthly_cents,
)
from hoofline.contract_lifecycle import end_contract, give_notice
from hoofline.contracts import (
    activate_contract,
    cancel_contract,
    create_contract,
    get_contract,
    list_contracts,
    resume_contract,
    suspend_contract,
    transition_contract,
)
from hoofline.livery_report import livery_health, livery_metrics
