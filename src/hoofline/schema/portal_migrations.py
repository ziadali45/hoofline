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

from hoofline.schema import base

_META, Migration = base.META, base.Migration
_in, _fk, _index, _table = base.enum_check, base.fk, base.index, base.table

SCOPES = ("profile", "horses", "invoices", "contracts", "requests")
_KINDS = ("contact_update", "horse_care", "visit", "lesson", "contract_change", "other")

PORTAL_MIGRATIONS: tuple[base.Migration, ...] = (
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
            "revoked_at TEXT, revoked_by TEXT, revoke_reason TEXT, "
            + _META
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
    Migration(
        97,
        "portal_requests",
        _table(
            "portal_requests",
            "id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, "
            + _fk("owner_id", "owners")
            + "token_id INTEGER REFERENCES portal_tokens (id), "
            "horse_id INTEGER REFERENCES horses (id), kind TEXT NOT NULL "
            + _in("kind", _KINDS)
            + ", subject TEXT NOT NULL, body TEXT NOT NULL, "
            "amount_cents INTEGER CHECK (amount_cents IS NULL OR amount_cents >= 0), "
            "status TEXT NOT NULL DEFAULT 'pending' "
            + _in("status", ("pending", "approved", "rejected", "cancelled"))
            + ", decided_at TEXT, decided_by TEXT, decision_note TEXT, "
            + _META
            + ", CHECK ((status = 'pending') = (decided_at IS NULL)), "
            "CHECK ((decided_at IS NULL) = (decided_by IS NULL))",
            _index("idx_portal_requests_owner", "portal_requests", "owner_id, status, id"),
            _index("idx_portal_requests_status", "portal_requests", "status, kind, id"),
            _index("idx_portal_requests_horse", "portal_requests", "horse_id, status"),
        ),
    ),
    Migration(
        98,
        "portal_request_events",
        _table(
            "portal_request_events",
            "id INTEGER PRIMARY KEY, "
            + _fk("request_id", "portal_requests")
            + "event TEXT NOT NULL "
            + _in("event", ("submitted", "approved", "rejected", "cancelled", "comment"))
            + ", actor TEXT NOT NULL, note TEXT, at TEXT NOT NULL",
            _index("idx_portal_events_request", "portal_request_events", "request_id, id"),
            _index("idx_portal_events_actor", "portal_request_events", "actor, at"),
        ),
    ),
    Migration(
        99,
        "portal_access_log",
        _table(
            "portal_access_log",
            "id INTEGER PRIMARY KEY, token_id INTEGER REFERENCES portal_tokens (id), "
            "owner_id INTEGER REFERENCES owners (id), action TEXT NOT NULL "
            + _in(
                "action",
                (
                    "authenticate",
                    "view",
                    "request_create",
                    "request_cancel",
                    "request_list",
                    "request_comment",
                ),
            )
            + ", scope TEXT "
            + _in("scope", SCOPES)
            + ", result TEXT NOT NULL "
            + _in("result", ("allowed", "denied"))
            + ", reason TEXT, actor TEXT NOT NULL, at TEXT NOT NULL, "
            "CHECK ((result = 'denied') = (reason IS NOT NULL))",
            _index("idx_portal_access_token", "portal_access_log", "token_id, at"),
            _index("idx_portal_access_result", "portal_access_log", "result, at"),
            _index("idx_portal_access_owner", "portal_access_log", "owner_id, at"),
        ),
    ),
)
