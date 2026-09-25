"""Static command-to-permission table for the CLI guard.

Every mutating CLI command maps to one permission code; read-only
verbs map to ``None``. The guard runs before the handler opens its
transaction, and a denial is audited as ``auth.denied`` (see
:mod:`hoofline.access_permissions`). Enforcement starts once the
database is migrated to the access block and at least one user
exists; before that the yard is in bootstrap and handlers keep
their existing behaviour. ``init`` itself is the bootstrap path.
"""

from __future__ import annotations

# Top-level command -> permission for its mutating subcommands.
_DOMAIN: dict[str, str] = {
    "owner": "owner.update", "horse": "horse.update",
    "box": "yard.manage", "paddock": "yard.manage", "turnout": "yard.manage",
    "contract": "contract.update", "price": "billing.price",
    "invoice": "invoice.create", "payment": "payment.record",
    "credit": "credit.issue", "billing": "billing.price",
    "stock": "stock.manage", "feed": "feed.plan",
    "pro": "health.manage", "visit": "health.manage", "vacc": "health.manage",
    "worm": "health.manage", "health": "health.manage",
    "instructor": "instructor.manage", "lesson": "lesson.manage",
    "arena": "arena.manage", "staff": "staff.manage", "shift": "rota.manage",
    "rota": "rota.manage", "leave": "rota.manage",
    "vehicle": "transport.manage", "hire-box": "transport.manage",
    "transport": "transport.manage", "competition": "competition.manage",
    "class": "competition.manage", "entry": "competition.manage",
    "result": "competition.manage", "tack": "tack.manage",
    "notify": "notify.manage", "digest": "notify.manage",
    "facility": "facility.manage", "breeding": "breeding.manage",
    "insurance": "insurance.manage",
    "data": "data.manage", "portal": "portal.manage",
    "user": "user.manage", "perm": "user.manage",
}  # fmt: skip

# (command, subcommand) overrides where the domain default is wrong.
_OVERRIDES: dict[tuple[str, str], str] = {
    ("owner", "add"): "owner.create",
    ("owner", "archive"): "owner.archive",
    ("horse", "add"): "horse.create",
    ("horse", "retire"): "horse.archive",
    ("horse", "deceased"): "horse.archive",
    ("contract", "create"): "contract.create",
    ("contract", "end"): "contract.end",
    ("contract", "cancel"): "contract.end",
    ("invoice", "issue"): "invoice.issue",
    ("invoice", "void"): "invoice.void",
    ("billing", "setting"): "user.manage",
    ("dq", "run"): "dq.run",
    ("dq", "acknowledge"): "dq.resolve",
    ("dq", "resolve"): "dq.resolve",
    ("dq", "wontfix"): "dq.resolve",
    ("audit", "export"): "audit.export",
    # Report mutations (definitions, runs) need the snapshot grant;
    # ``report kpi snapshot`` is matched exactly in permission_for.
    ("report", "run"): "report.snapshot",
    ("report", "set"): "report.snapshot",
    ("report", "archive"): "report.snapshot",
    ("report", "reactivate"): "report.snapshot",
    ("data", "restore"): "data.restore",
    ("data", "import-bundle"): "data.restore",
    ("portal", "token"): "portal.manage",
}

_READ_VERBS = frozenset(
    {"list", "show", "metrics", "statement", "fees", "timetable", "bookings",
     "booking", "due", "check", "verify", "balance", "pay", "manifest",
     "charge", "overdue", "value-report", "spend", "health", "season",
     "attention"}
)  # fmt: skip


def permission_for(command: str, subcommands: tuple[str, ...]) -> str | None:
    """Permission a mutating command needs, or None for reads."""
    if command == "report" and subcommands[:2] == ("kpi", "snapshot"):
        return "report.snapshot"
    for sub in subcommands:
        override = _OVERRIDES.get((command, sub))
        if override is not None:
            return override
    if command in ("report", "dq", "audit"):
        return None  # only their override verbs above mutate
    if subcommands and subcommands[-1] in _READ_VERBS:
        return None
    if command == "perm" and subcommands[:1] in (("list",), ("check",)):
        return None
    return _DOMAIN.get(command)
