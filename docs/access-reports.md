# Access, reports, data quality, audit (migrations 80-84)

Roles live on the foundation `users` table; this group adds the
permission catalog and role grants (80-81), report snapshots (82),
data-quality issues (83), and audit export records (84). Money is
integer USD cents everywhere; KPI ratios are integer basis points.

## Users and permissions

```bash
hoofline --db yard.db user add joh --actor boot --display-name "Jo Hart" --role owner
hoofline --db yard.db user list --role staff
hoofline --db yard.db user role sam --actor joh --role manager
hoofline --db yard.db user deactivate sam --actor joh
hoofline --db yard.db perm list --role staff
hoofline --db yard.db perm check vic horse.create
hoofline --db yard.db perm grant invoice.issue --role staff --actor joh
hoofline --db yard.db perm revoke invoice.issue --role staff --actor joh
hoofline --db yard.db perm seed --actor joh
```

Usernames are the actor identity: lower-case, 3-32 chars of
`[a-z0-9._-]`, unique, never reused after deactivation. Roles are
`owner|manager|staff|instructor|viewer`. Permission codes are
`domain.action` (for example `invoice.issue`, `horse.update`).

Seed matrix: owner holds everything and bypasses grant checks
(still audited); manager is everything except `user.manage`;
staff run daily operations but cannot issue or void invoices;
instructors manage lessons/arena and read health; viewer is
read-only everywhere (granting a non-read code to viewer is a
conflict). Seeding is idempotent and never resurrects a revoked
grant: a role's seed grants are inserted only while that role
holds no grants at all. The catalog seeds lazily on the first
guarded command after migration, or explicitly via `perm seed`.

## The CLI guard

Every mutating CLI command maps through a static
command-to-permission table (`access_guard.permission_for`) and is
checked before the handler opens its transaction. Denial is
`PermissionDeniedError` (exit 5) and is itself audited as
`auth.denied` with the permission and reason. Read-only verbs need
no permission. Enforcement starts once the database is migrated
to the access block and at least one user exists; before the
first user, checks pass as bootstrap so a fresh yard can create
its owner. Once any user exists, unknown or inactive actors are
denied. The last active owner cannot be demoted or deactivated.
