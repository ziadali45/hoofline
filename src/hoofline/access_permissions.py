"""Permission seeding, grants, and checks (migrations 80-81).

Seeding is idempotent: catalog rows are inserted only when
missing, and a role's seed grants only when that role holds no
grants at all, so re-running (e.g. via ``init``) never resurrects
a grant an owner revoked. The owner role bypasses grant checks but is still
audited by the mutation it performs. Until the first user exists,
checks pass as ``bootstrap`` so a fresh yard can create its owner;
once any user exists, unknown or inactive actors are denied.
"""

from __future__ import annotations

from hoofline.access_common import PERMISSIONS, SEED_MATRIX, audit, permission_code, role
from hoofline.errors import ConflictError, PermissionDeniedError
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
            held = conn.execute(
                "SELECT COUNT(*) FROM role_permissions WHERE role = ?", (role_name,)
            ).fetchone()
            if held is not None and int(held[0]) > 0:
                continue  # role already seeded/customized; never resurrect revokes
            for code in codes:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO role_permissions"
                    " (role, permission_code, granted_by, granted_at) VALUES (?, ?, ?, ?)",
                    (role_name, code, who, stamp),
                )
                added_grants += cursor.rowcount
        detail: dict[str, object] = {"permissions_added": added_codes, "grants_added": added_grants}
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


def _grant_guard(role_name: str, code: str) -> None:
    if role_name == "owner":
        raise ConflictError("owner role bypasses grants; grants are not editable", detail=code)
    if role_name == "viewer" and not code.endswith(".read"):
        raise ConflictError("viewer is read-only everywhere", detail=code)


def grant_permission(store: Store, *, actor: str, for_role: str, code: str) -> dict[str, object]:
    who, clean_role, clean_code = require_actor(actor), role(for_role), permission_code(code)
    _grant_guard(clean_role, clean_code)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        domain, action = clean_code.split(".")
        conn.execute(
            "INSERT OR IGNORE INTO permissions (code, domain, action, description,"
            " created_at, created_by, updated_at, updated_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (clean_code, domain, action, f"{domain} {action}", stamp, who, stamp, who),
        )
        cursor = conn.execute(
            "INSERT OR IGNORE INTO role_permissions"
            " (role, permission_code, granted_by, granted_at) VALUES (?, ?, ?, ?)",
            (clean_role, clean_code, who, stamp),
        )
        if cursor.rowcount == 0:
            raise ConflictError(
                "role already holds permission", detail=f"{clean_role}:{clean_code}"
            )
        audit(conn, who, "perm.grant", "permission", clean_code, {"role": clean_role}, stamp)
    return {"role": clean_role, "permission": clean_code, "granted": True}


def revoke_permission(store: Store, *, actor: str, for_role: str, code: str) -> dict[str, object]:
    who, clean_role, clean_code = require_actor(actor), role(for_role), permission_code(code)
    _grant_guard(clean_role, clean_code)
    stamp = utc_now_iso()
    with store.transaction() as conn:
        cursor = conn.execute(
            "DELETE FROM role_permissions WHERE role = ? AND permission_code = ?",
            (clean_role, clean_code),
        )
        if cursor.rowcount == 0:
            raise ConflictError(
                "role does not hold permission", detail=f"{clean_role}:{clean_code}"
            )
        audit(conn, who, "perm.revoke", "permission", clean_code, {"role": clean_role}, stamp)
    return {"role": clean_role, "permission": clean_code, "granted": False}


def check_permission(store: Store, *, actor: str, code: str) -> dict[str, object]:
    """Resolve one actor/code pair; never raises for a denial."""
    who, clean_code = require_actor(actor), permission_code(code)
    result: dict[str, object] = {"actor": who, "permission": clean_code}
    user = store.query_one("SELECT role, is_active FROM users WHERE username = ?", (who,))
    if user is None:
        any_user = store.query_one("SELECT COUNT(*) AS n FROM users")
        bootstrap = any_user is not None and int(str(any_user["n"])) == 0
        reason = "bootstrap: no users yet" if bootstrap else "unknown actor"
        return {**result, "role": None, "allowed": bootstrap, "reason": reason}
    user_role = str(user["role"])
    if not int(str(user["is_active"])):
        return {**result, "role": user_role, "allowed": False, "reason": "inactive user"}
    if user_role == "owner":
        return {**result, "role": user_role, "allowed": True, "reason": "owner bypass"}
    grant = store.query_one(
        "SELECT 1 AS held FROM role_permissions WHERE role = ? AND permission_code = ?",
        (user_role, clean_code),
    )
    allowed = grant is not None
    reason = "granted" if allowed else f"role {user_role} lacks {clean_code}"
    return {**result, "role": user_role, "allowed": allowed, "reason": reason}


def require_permission(store: Store, *, actor: str, code: str) -> dict[str, object]:
    """Allow, or audit ``auth.denied`` and raise PermissionDeniedError."""
    verdict = check_permission(store, actor=actor, code=code)
    if verdict["allowed"]:
        return verdict
    stamp = utc_now_iso()
    with store.transaction() as conn:
        detail: dict[str, object] = {"permission": code, "reason": str(verdict["reason"])}
        audit(
            conn, str(verdict["actor"]), "auth.denied", "user", str(verdict["actor"]), detail, stamp
        )
    raise PermissionDeniedError(f"permission denied: {code}", detail=str(verdict["reason"]))
