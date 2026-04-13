"""Owner portal: public facade over the portal modules.
Implementation lives in :mod:`hoofline.portal_tokens` (hashed,
scoped, expiring tokens), :mod:`hoofline.portal_views` (scoped
self-service views), :mod:`hoofline.portal_requests` (requests and
approvals), and :mod:`hoofline.portal_report`; see docs/portal.md.
"""

from __future__ import annotations

from hoofline.portal_common import (
    ACCESS_ACTIONS,
    MAX_TTL_DAYS,
    REQUEST_KINDS,
    REQUEST_STATUSES,
    REQUEST_TRANSITIONS,
    SCOPES,
    TOKEN_STATUSES,
    Principal,
    hash_token,
    validate_scopes,
)
from hoofline.portal_report import portal_health, portal_metrics, portal_tables_present
from hoofline.portal_requests import (
    cancel_own_request,
    cancel_request,
    comment_own_request,
    comment_request,
    create_request,
    decide_request,
    get_request,
    list_own_requests,
    list_request_events,
    list_requests,
)
from hoofline.portal_tokens import (
    authenticate,
    expire_tokens,
    get_token,
    issue_token,
    list_access,
    list_tokens,
    revoke_token,
    rotate_token,
)
from hoofline.portal_views import portal_view

__all__ = [
    "ACCESS_ACTIONS",
    "MAX_TTL_DAYS",
    "REQUEST_KINDS",
    "REQUEST_STATUSES",
    "REQUEST_TRANSITIONS",
    "SCOPES",
    "TOKEN_STATUSES",
    "Principal",
    "authenticate",
    "cancel_own_request",
    "cancel_request",
    "comment_own_request",
    "comment_request",
    "create_request",
    "decide_request",
    "expire_tokens",
    "get_request",
    "get_token",
    "hash_token",
    "issue_token",
    "list_access",
    "list_own_requests",
    "list_request_events",
    "list_requests",
    "list_tokens",
    "portal_health",
    "portal_metrics",
    "portal_tables_present",
    "portal_view",
    "revoke_token",
    "rotate_token",
    "validate_scopes",
]
