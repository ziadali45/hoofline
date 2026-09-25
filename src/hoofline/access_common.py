"""Shared helpers for access, reports, DQ, and audit (80-84).

Permission codes are ``domain.action``. The catalog below is the
seed matrix from the design: manager is everything except
``user.manage``; staff run daily operations but cannot issue or
void invoices; instructors manage lessons/arena and read health;
viewer is read-only everywhere; the owner role bypasses checks but
is still audited. Mutations run in ``BEGIN IMMEDIATE`` transactions
with their audit entry in the same commit. See
``docs/access-reports.md``.
"""

from __future__ import annotations

import re

from hoofline.errors import ValidationError
from hoofline.health_common import audit, meta_view, paged, total
from hoofline.records import check_transition as check_transition
from hoofline.validation import require_choice, require_text

__all__ = ["audit", "check_transition", "meta_view", "paged", "total"]

ROLES = ("owner", "manager", "staff", "instructor", "viewer")

# Domain -> actions; codes are f"{domain}.{action}".
_CATALOG: dict[str, tuple[str, ...]] = {
    "user": ("manage", "read"),
    "owner": ("create", "update", "archive", "read"),
    "horse": ("create", "update", "archive", "read"),
    "yard": ("manage", "read"),
    "contract": ("create", "update", "end", "read"),
    "billing": ("price", "read"),
    "invoice": ("create", "issue", "void"),
    "payment": ("record",),
    "credit": ("issue",),
    "stock": ("manage", "read"),
    "feed": ("plan",),
    "health": ("manage", "read"),
    "lesson": ("manage", "read"),
    "instructor": ("manage",),
    "arena": ("manage", "read"),
    "rota": ("manage", "read"),
    "staff": ("manage",),
    "transport": ("manage", "read"),
    "competition": ("manage", "read"),
    "tack": ("manage", "read"),
    "notify": ("manage", "read"),
    "facility": ("manage", "read"),
    "breeding": ("manage", "read"),
    "insurance": ("manage", "read"),
    "report": ("read", "snapshot"),
    "dq": ("run", "resolve", "read"),
    "audit": ("read", "export"),
    "data": ("manage", "restore"),
    "portal": ("manage", "read"),
}

PERMISSIONS: tuple[str, ...] = tuple(
    f"{domain}.{action}" for domain, actions in _CATALOG.items() for action in actions
)
READ_PERMISSIONS: tuple[str, ...] = tuple(code for code in PERMISSIONS if code.endswith(".read"))

_STAFF = (
    "owner.create", "owner.update", "horse.create", "horse.update", "yard.manage",
    "contract.create", "contract.update", "payment.record", "stock.manage",
    "feed.plan", "health.manage", "lesson.manage", "arena.manage",
    "transport.manage", "competition.manage", "tack.manage", "notify.manage",
    "facility.manage", "breeding.manage", "insurance.manage", "dq.run",
    "data.manage", "portal.manage",
)  # fmt: skip
SEED_MATRIX: dict[str, tuple[str, ...]] = {
    "owner": PERMISSIONS,
    "manager": tuple(code for code in PERMISSIONS if code != "user.manage"),
    "staff": (*_STAFF, *READ_PERMISSIONS),
    "instructor": ("lesson.manage", "arena.manage", *READ_PERMISSIONS),
    "viewer": READ_PERMISSIONS,
}

_CODE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")


def role(value: str) -> str:
    return require_choice(value, "role", ROLES)


def permission_code(value: str) -> str:
    """Validate ``domain.action`` shape and catalog membership."""
    cleaned = require_text(value, "permission", max_length=60)
    if not _CODE.match(cleaned):
        raise ValidationError("permission must be domain.action", detail=cleaned)
    if cleaned not in PERMISSIONS:
        raise ValidationError("unknown permission", detail=cleaned)
    return cleaned
