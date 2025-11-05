"""Portal metrics, health invariants, and top-level wiring."""
from __future__ import annotations

from pathlib import Path

from tests.portal_fixtures import STAMP, portal_setup

from hoofline import portal
from hoofline.observability import health_report, metric_counters
from hoofline.store import Store


def test_metrics_count_tokens_requests_access(yard_store: Store) -> None:
    setup = portal_setup(yard_store)
    raw = str(setup["raw"])
    portal.create_request(yard_store, raw, kind="visit", subject="Farrier",
                          body="Book next week", amount_cents=8000, at=STAMP)
    portal.portal_view(yard_store, raw, scope="horses", at=STAMP)
    metrics = portal.portal_metrics(yard_store, at=STAMP)
    assert metrics["tokens_total"] == 1
    assert metrics["tokens_by_scope"] == {"profile": 1, "horses": 1, "invoices": 1,
                                          "contracts": 1, "requests": 1}
    assert metrics["tokens_expiring_7d"] == 0
    assert metrics["requests_pending"] == 1
    assert metrics["pending_amount_cents"] == 8000
    assert metrics["access_by_result"] == {"allowed": 2}
    assert metrics["broken_invariants"] == 0
    assert portal.portal_health(yard_store, at=STAMP)["status"] == "ok"


def test_health_errors_on_broken_invariants(yard_store: Store) -> None:
    setup = portal_setup(yard_store)
    with yard_store.transaction() as conn:
        conn.execute("DELETE FROM portal_token_scopes WHERE token_id = ?",
                     (setup["token"]["id"],))  # type: ignore[index]
    health = portal.portal_health(yard_store, at=STAMP)
    assert health["status"] == "error"
    assert "1 portal invariant violations" in str(health["detail"])


def test_health_unmigrated_and_top_level_wiring(yard_store: Store,
                                                tmp_path: Path) -> None:
    with Store(tmp_path / "fresh.db") as fresh:
        assert portal.portal_health(fresh)["status"] == "error"
        assert "not migrated" in str(portal.portal_health(fresh)["detail"])
    setup = portal_setup(yard_store)
    assert setup["token"]["status"] == "active"  # type: ignore[index]
    report = health_report(yard_store)
    checks = {check["name"]: check for check in report["checks"]}  # type: ignore[union-attr]
    assert checks["portal"]["status"] == "ok"
    assert report["metrics"]["portal"]["tokens_total"] == 1  # type: ignore[index]
    counters = metric_counters(yard_store)
    assert counters["portal_tokens_total"] == 1
    assert counters["portal_tokens_by_scope_horses"] == 1
