"""Owner portal migrations 95-99 (self-service access).

Tokens are stored only as SHA-256 hashes: the raw token is shown
once at issue/rotation and can never be read back. Each token is
scoped (profile/horses/invoices/contracts/requests), expires, and
can be revoked; every authentication attempt, allowed or denied,
lands in the access log. Owner requests carry an optional amount
in integer USD cents and move pending -> approved/rejected/
cancelled with an append-only event trail. See docs/portal.md.
"""
from __future__ import annotations

from hoofline.schema.base import META as _META
from hoofline.schema.base import Migration
from hoofline.schema.base import enum_check as _in
from hoofline.schema.base import fk as _fk
from hoofline.schema.base import index as _index
from hoofline.schema.base import table as _table

SCOPES = ("profile", "horses", "invoices", "contracts", "requests")
_KINDS = ("contact_update", "horse_care", "visit", "lesson", "contract_change", "other")

PORTAL_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        95,
        "portal_tokens",
        _table(
            "portal_tokens",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + _fk("owner_id", "owners")
            + "label TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE "
            "CHECK (length(token_hash) = 64), status TEXT NOT NULL DEFAULT 'active' "
            + _in("status", ("active", "revoked", "expired"))
            + ", expires_at TEXT NOT NULL, last_used_at TEXT, "
            "use_count INTEGER NOT NULL DEFAULT 0 CHECK (use_count >= 0), "
            "revoked_at TEXT, revoked_by TEXT, revoke_reason TEXT, " + _META
            + ", CHECK (expires_at > created_at), "
            "CHECK ((status = 'revoked') = (revoked_at IS NOT NULL)), "
            "CHECK ((revoked_at IS NULL) = (revoked_by IS NULL))",
            _index("idx_portal_tokens_owner", "portal_tokens", "owner_id, status, expires_at"),
            _index("idx_portal_tokens_expiry", "portal_tokens", "status, expires_at"),
        ),
    ),
    Migration(
        96,
        "portal_token_scopes",
        _table(
            "portal_token_scopes",
            "token_id INTEGER NOT NULL REFERENCES portal_tokens (id), scope TEXT NOT NULL "
            + _in("scope", SCOPES)
            + ", PRIMARY KEY (token_id, scope)",
            _index("idx_portal_scopes_scope", "portal_token_scopes", "scope, token_id"),
        ),
    ),
)
