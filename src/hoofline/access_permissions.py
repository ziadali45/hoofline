"""Permission seeding, grants, and checks (migrations 80-81).

Seeding is idempotent: catalog rows and seed-matrix grants are
inserted only when missing, so re-running never resets a grant an
owner revoked. The owner role bypasses grant checks but is still
audited by the mutation it performs. Until the first user exists,
checks pass as ``bootstrap`` so a fresh yard can create its owner;
once any user exists, unknown or inactive actors are denied.
"""

from __future__ import annotations

from hoofline.access_common import PERMISSIONS, SEED_MATRIX, audit, role
from hoofline.records import utc_now_iso
from hoofline.store import Store
from hoofline.validation import require_actor


def seed_permissions(store: Store, *, actor: str) -> dict[str, object]:
    """Insert missing catalog rows and seed grants; report counts."""
    who, stamp = require_actor(actor), utc_now_iso()
    added_codes = added_grants = 0
    with store.transaction() as conn:
        for code in PERMISSIONS:
            domain, action = code.split(".")
            cursor = conn.execute(
                "INSERT OR IGNORE INTO permissions (code, domain, action, description,"
                " created_at, created_by, updated_at, updated_by)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (code, domain, action, f"{domain} {action}", stamp, who, stamp, who),
            )
            added_codes += cursor.rowcount
        for role_name, codes in SEED_MATRIX.items():
            for code in codes:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO role_permissions"
                    " (role, permission_code, granted_by, granted_at) VALUES (?, ?, ?, ?)",
                    (role_name, code, who, stamp),
                )
                added_grants += cursor.rowcount
        detail = {"permissions_added": added_codes, "grants_added": added_grants}
        audit(conn, who, "perm.seed", "permission", "catalog", detail, stamp)
    return detail


def list_permissions(store: Store, *, for_role: str | None = None) -> dict[str, object]:
    """Catalog with the roles holding each code (seeded or granted)."""
    rows = store.query("SELECT code, domain, action, description FROM permissions ORDER BY code")
    grants = store.query("SELECT role, permission_code FROM role_permissions ORDER BY role")
    by_code: dict[str, list[str]] = {}
    for grant in grants:
        by_code.setdefault(str(grant["permission_code"]), []).append(str(grant["role"]))
    items = [
        {**row, "roles": by_code.get(str(row["code"]), [])}
        for row in rows
        if for_role is None or role(for_role) in by_code.get(str(row["code"]), [])
    ]
    return {"items": items, "total": len(items)}
