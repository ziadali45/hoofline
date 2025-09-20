"""Portal metrics and health invariants.
Invariants: every token carries at least one scope and a 64-hex
hash, revoked tokens carry their revocation stamp, decided requests
carry decider/stamp (pending carry neither), and a request's token
belongs to the same owner. Active-but-past-expiry tokens warn (run
the expiry sweep); broken invariants error. Amounts are USD cents.
"""
from __future__ import annotations

from datetime import timedelta

from hoofline.records import counts_by_status as group
from hoofline.records import (
    format_stamp,
    invariant_health,
    missing_health,
    parse_stamp,
    scalar_int,
    stamp,
    table_present,
    total,
)
from hoofline.store import Store

_BROKEN = (
    "SELECT (SELECT COUNT(*) FROM portal_tokens t WHERE NOT EXISTS"
    "  (SELECT 1 FROM portal_token_scopes s WHERE s.token_id = t.id))"
    " + (SELECT COUNT(*) FROM portal_tokens WHERE length(token_hash) != 64"
    "    OR (status = 'revoked') != (revoked_at IS NOT NULL))"
    " + (SELECT COUNT(*) FROM portal_requests"
    "    WHERE (status = 'pending') != (decided_at IS NULL))"
    " + (SELECT COUNT(*) FROM portal_requests r JOIN portal_tokens t"
    "    ON t.id = r.token_id WHERE t.owner_id != r.owner_id) AS n"
)


def portal_metrics(store: Store, *, at: str | None = None) -> dict[str, object]:
    """Aggregate portal counters for health/metrics reporting."""
    when = stamp(at)
    soon = format_stamp(parse_stamp(when, "at") + timedelta(days=7))
    return {
        "tokens_total": total(store, "portal_tokens"),
        "tokens_by_status": group(store, "portal_tokens"),
        "tokens_by_scope": group(store, "portal_token_scopes", "scope"),
        "tokens_active": total(store, "portal_tokens WHERE status = 'active'"),
        "tokens_past_expiry": total(
            store, "portal_tokens WHERE status = 'active' AND expires_at <= ?", (when,)),
        "tokens_expiring_7d": total(
            store, "portal_tokens WHERE status = 'active'"
                   " AND expires_at > ? AND expires_at <= ?", (when, soon)),
        "token_uses_total": scalar_int(
            store, "SELECT SUM(use_count) AS n FROM portal_tokens"),
        "requests_total": total(store, "portal_requests"),
        "requests_by_status": group(store, "portal_requests"),
        "requests_by_kind": group(store, "portal_requests", "kind"),
        "requests_pending": total(store, "portal_requests WHERE status = 'pending'"),
        "pending_amount_cents": scalar_int(
            store, "SELECT SUM(amount_cents) AS n FROM portal_requests"
                   " WHERE status = 'pending'"),
        "access_total": total(store, "portal_access_log"),
        "access_by_result": group(store, "portal_access_log", "result"),
        "access_denied": total(store, "portal_access_log WHERE result = 'denied'"),
        "broken_invariants": scalar_int(store, _BROKEN),
    }


def portal_tables_present(store: Store) -> bool:
    return table_present(store, "portal_tokens")


def portal_health(store: Store, *, at: str | None = None) -> dict[str, object]:
    """Invariant status/detail for the top-level health report."""
    if not portal_tables_present(store):
        return missing_health("portal", status="error")
    metrics = portal_metrics(store, at=at)
    broken = invariant_health("portal", metrics, ("broken_invariants",))
    if broken is not None:
        return broken
    past = int(str(metrics["tokens_past_expiry"]))
    detail = (f"{metrics['tokens_active']} active tokens, "
              f"{metrics['requests_pending']} pending requests, "
              f"{metrics['access_denied']} denied attempts, {past} past expiry")
    return {"status": "warn" if past else "ok", "detail": detail}
