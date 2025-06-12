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

from hoofline.health_common import audit, meta_view, paged, total
from hoofline.stock import _check_transition

__all__ = ["audit", "meta_view", "paged", "total"]

check_transition = _check_transition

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
    "report": ("read", "snapshot"),
    "dq": ("run", "resolve", "read"),
    "audit": ("read", "export"),
}

PERMISSIONS: tuple[str, ...] = tuple(
    f"{domain}.{action}" for domain, actions in _CATALOG.items() for action in actions
)
READ_PERMISSIONS: tuple[str, ...] = tuple(code for code in PERMISSIONS if code.endswith(".read"))
