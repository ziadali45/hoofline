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

## Reports and KPIs

```bash
hoofline --db yard.db report occupancy --from 2026-01-01 --to 2026-01-31
hoofline --db yard.db report revenue --from 2026-01-01 --to 2026-01-31 --save --actor joh
hoofline --db yard.db report arrears --today 2026-02-15
hoofline --db yard.db report lessons --from 2026-01-01 --to 2026-01-31
hoofline --db yard.db report feed-cost --from 2026-01-01 --to 2026-01-31
hoofline --db yard.db report health --today 2026-01-31
hoofline --db yard.db report staff --from 2026-01-01 --to 2026-01-31
hoofline --db yard.db report snapshots --kind revenue
hoofline --db yard.db report snapshot RPT-ABC123
```

Every KPI prints numerator, denominator, and basis points — never
a bare percent. A zero denominator yields `value_bp: null` with
the counts still shown. Periods are inclusive yard-local dates.

- Occupancy: occupied box-days / available box-days (retired
  boxes excluded; assignment ranges are half-open `[from, to)`).
- Revenue: issued invoice lines (draft/void excluded) summed in
  USD cents by livery package and issued month, tax split out.
- Arrears: open balances (total - paid - credited) aged into
  0-30 / 31-60 / 61-90 / 90+ day buckets by due date;
  not-yet-due balances sit in 0-30.
- Lessons: completed / non-cancelled lessons in the period.
- Feed cost: issued stock value (x100 quantities, half-up per
  movement) per active-contract horse-day, in USD cents.
- Health: resident horses current on both vaccination and
  worming programmes, with the overdue refs listed.
- Staff: rota minutes by ISO week, overtime and approved
  minutes split out; absent assignments excluded.

`--save --actor NAME` freezes the payload as an immutable
snapshot (`RPT-` ref, permission `report.snapshot`) that can be
reprinted exactly after the underlying records move on.
