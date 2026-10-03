# Changelog

All notable changes to Hoofline are documented here. The format
follows Keep a Changelog, and versions follow Semantic Versioning.

## [Unreleased]

## [0.2.0] - 2025-09-23

### Added

- Data portability (migrations 100-104): canonical-JSON export
  bundles (`EXP-`) with per-section SHA-256 manifest checksums;
  verified import preserving refs, skipping unchanged rows, and
  reporting or rolling back conflicts; exact-header CSV
  importers for owners and horses (all-or-nothing, idempotent
  skips, failed runs recorded with line numbers); online
  backup/restore with read-only integrity/FK/schema
  verification and overwrite guards; a rebuildable token
  search index over owners and horses; `data` CLI commands, a
  `portability` health check, and `metrics.portability`. Schema
  version is now 104. See `docs/portability.md`.
- Owner portal (migrations 95-99): scoped, expiring access tokens
  (`PTK-` refs) stored only as SHA-256 hashes, raw token shown once
  at issue/rotation, immediate revocation, expiry sweep, and an
  access log of allowed/denied attempts; scoped self-service views
  (profile/horses/invoices/contracts/requests) of exactly one
  owner's data; requests (`PRQ-` refs) with staff approve/reject/
  cancel, owner cancel/comment, and an append-only event trail;
  `portal` CLI commands, a `portal` health check, and
  `metrics.portal`. See `docs/portal.md`.
- Reports and analytics (migrations 90-94): saved definitions
  (`RPT-` refs) over occupancy, revenue, arrears ageing, lessons,
  feed cost, health compliance, staff hours, and a summary bundle,
  with validated params and an archive lifecycle; persisted runs
  (`RUN-`) snapshotting grouped rows, KPI snapshots (`KPI-`,
  numerator/denominator beside every basis-point value, zero
  denominator yields null), and per-invoice ageing entries in one
  `BEGIN IMMEDIATE` transaction, with failed runs recorded and the
  typed error still raised; live analytics and standalone KPI
  snapshots under `hoofline report ...`; a `reports` health check
  and `metrics.reports` counters. Money stays integer USD cents.
  See `docs/reports.md`.
- Notifications and reminders (migrations 75-79): rules binding
  events (invoice due/overdue, vaccination/worming due, visit and
  lesson tomorrow, passport expiry, stock reorder, tack fit due and
  loan overdue, contract notice end) to log/email/sms/webhook
  channels with lead days; an idempotent sweep queueing `NTF-`
  notifications under a unique `rule|entity|due_date` dedupe key;
  delivery attempts recorded honestly (no configured transport
  stays queued with an explicit reason, never fake-sent; failures
  retry +1h/+6h/+24h then go dead; disabled rules suppress);
  reminder schedules with validated cron-like expressions; period
  digests (day/month/ISO week) with snapshotted status counts;
  `notify`/`digest` CLI commands, a `notifications` health check,
  and `metrics.notifications`. See `docs/notifications.md`.
- Access, reports, data quality, audit (migrations 80-84):
  permission catalog (`domain.action`) and role grants with a
  seed matrix (manager all but `user.manage`, staff daily ops
  without invoice issue/void, instructor lessons/arena plus
  health read, viewer read-only, owner bypass still audited);
  a static command-to-permission CLI guard denying with exit 5
  and an audited `auth.denied` entry, bootstrap until the first
  user exists, last-active-owner protection.
- KPI reports (occupancy, revenue by package/month, arrears
  ageing, lesson utilization, feed cost per horse-day, health
  compliance, staff hours/overtime by week) always printing
  numerator, denominator, and basis points in USD cents, with
  immutable snapshots (`RPT-` refs).
- Data-quality checks (orphans, shares, negative stock, invoice
  totals, audit chain, expired passports, contract without box,
  duplicates) persisting deduplicated issues (`DQI-` refs) with
  an acknowledge/resolve/wontfix lifecycle; never auto-fix.
- Audit list/show/verify/export over the hash chain, exports
  recorded (`EXP-` refs) and round-tripping through verification.
- `user`, `perm`, `report`, `dq`, and `audit` CLI commands with
  `--json` mirroring text, an `access` health check, and
  `metrics.access` counters. Guide: `docs/access-reports.md`.
- Staff rotas (migrations 55-59): staff (`STF-` refs) with roles,
  hourly USD-cent rates, and weekly caps in hundredths of an hour;
  shift definitions by code with unpaid breaks and explicit
  overnight wrap; dated assignments (`ROT-` refs) snapshotting
  window, paid minutes, break, and rate.
- Assignment rules in one `BEGIN IMMEDIATE` transaction: active
  staff/shift, half-open overlap, 11-hour rest either side, no
  overlap with approved leave, and the exact Monday-Sunday weekly
  cap unless explicit overtime with a reason is recorded.
- Swaps (original marked `swapped`, replacement revalidated and
  linked via `swapped_from_id`, both sides audited) and absences
  (terminal, unpaid, frees cap and rest).
- Time entries: UTC whole-minute clock in/out, approval fixing
  paid minutes (elapsed minus break, or fewer), and per-entry
  pay `round_half_up(approved_minutes * hourly_cents / 60)`.
- Leave requests (`LVE-` refs): requested/approved/declined/
  cancelled lifecycle, overlap guards both ways against live
  assignments.
- `staff`, `shift`, `rota`, and `leave` CLI commands with
  `--json` mirroring text output, a `rotas` health check, and
  `metrics.rotas` in health reports. Guide: `docs/staff-rotas.md`.
- Transport and box hire (migrations 60-64): vehicles (`VEH-`),
  bookings (`TRN-`) with half-open vehicle/horse/hire-box overlap
  and effective capacity (vehicle plus attached travelling boxes)
  checked in one `BEGIN IMMEDIATE` transaction, staff
  (manager/instructor) or named external driver, journey legs in
  km x10, exact mileage charge `base + round_half_up(per_km *
  km_x10 / 10) + hire rent` split among horses' primary owners
  with remainder cents to the first owner by ref, 48h cancellation
  (50%) and no-show (100%) fees in basis points, driver manifest,
  and transport health/metrics. See `docs/transport.md`.
- Competitions and entries (migrations 65-69): shows (`CMP-`
  refs) with a draft/open/closed/running/finished/cancelled
  lifecycle, classes with entry-fee cents and hard capacity,
  entries (`ENT-` refs) gated on passport coverage through the
  show end and vaccination current on the start date, fee
  snapshots with 100/50/0% withdrawal refund tiers in basis
  points, tied placings 1-6, prize recording, and entry fees
  linkable to same-owner invoices. Cancel refunds live entries
  in full; nothing is hard-deleted.
- `competition` / `class` / `entry` / `result` CLI groups with
  `--json`-mirrored text, allow-listed list sorts, and typed
  exit codes; competitions health check, `competition metrics`,
  and `competitions_*` Prometheus counters. See
  `docs/competitions.md`.
- Tack and equipment (migrations 70-74): items (`TAC-` refs,
  yard- or owner-owned) with condition/lifecycle moves, one active
  assignment and one active loan per item, maintenance and saddle
  fit checks scheduling the next check 180 days out, safety
  checks, loans with overdue tracking, and straight-line
  depreciated value over 60 months.
- Integrity block (migrations 85-89): foreign keys for references
  that shipped as plain integers — `horse_owners.owner_id`,
  box/turnout/feed `horse_id`, `stock_movements.plan_id`, and
  `lessons.package_id` — via data-preserving table rebuilds that
  refuse loudly over orphan rows. Schema version is now 89.
- Optional Sentry error tracking (`hoofline[sentry]` extra,
  `HOOFLINE_SENTRY_DSN`): off by default, PII-scrubbed events,
  loud configuration error when a DSN is set without the extra.
- `hoofline metrics`: health counters exported in Prometheus
  text format (`--json` mirrors the counter mapping).
- `pyproject.toml` pinning the full dependency set (structlog runtime,
  sentry/dev extras), Dependabot for GitHub Actions, and
  CI installing/auditing from the lockfile (`pip install -e .`).
- `docs/threat-model.md`: assets, actors, trust boundaries,
  STRIDE analysis, abuse cases, and PII retention guidance,
  linked from README and SECURITY.
- Owners and contacts (migrations 10-14): person/business owners
  (`OWN-` refs) with legal-name rules, unique normalized email,
  E.164-ish phone, and a prospect/active/suspended/archived lifecycle
  guarded by open contracts and unpaid invoices.
- Owner contacts with exactly one primary per channel, addresses with
  ISO-2 country, prioritized emergency contacts, and pinned notes.
- `owner` CLI group: add/show/list/update/activate/reactivate/
  suspend/archive plus contact/address/emergency/note subcommands,
  all `--json`-mirrored and actor-audited; owners health check.
- Email, phone, and country validators; `SCHEMA_VERSION` export.
- Horses and passports (migrations 15-19): horses with lifecycle
  `expected/resident/away/retired/deceased`, ownership shares in
  basis points summing to exactly 10,000 with one primary owner
  (`owner_id` is a plain integer, no foreign key yet),
  passports with unique 15-digit microchips and a 30-day expiry
  warning, measurements in kg x10 with 1-9 condition scores,
  soft-state flags, and append-only notes.
- `hoofline horse ...` CLI (add/show/list/update, arrive/away/
  return/retire/deceased, owner set-shares, passport set/show,
  measure/flag/note, stats) with `--actor` on mutations and
  `--json` mirroring text output; horse counts feed the `horses`
  health check and health metrics. Guide: `docs/horses.md`.
- Stables, paddocks, and turnout (migrations 20-24): boxes with
  derived occupancy, half-open box assignments with overlap checks
  both ways and the isolation-flag rule, paddocks with hard horse
  capacity, turnout groups, and out/in sessions with member
  snapshots and per-horse overlap checks. `horse_id` is a plain
  integer, no foreign key yet (see `docs/yard.md`).
- Yard CLI (`box`, `paddock`, `turnout`, `yard`) with `--actor` on
  mutations, `--limit/--offset/--sort` lists, and `--json` mirroring
  text fields; occupancy snapshot (numerator/denominator/basis
  points), yard metrics counters, and a `yard` health check with
  invariant-violation detection in the top-level health report.
- Feed, hay, and bedding stock (migrations 35-39): stock items with
  `STK-` references, a signed movement ledger (receipt, issue, waste,
  adjustment) that can never drive on-hand negative, weighted average
  cost in integer USD cents, and reorder lists where equality with
  the reorder level counts.
- Per-horse feed plans (`draft -> active -> superseded`, one active
  per horse) and idempotent `feed issue-day` generation per
  (plan, date, item) in a single transaction.
- Stock counts that record expected quantity and variance, creating
  an adjustment movement instead of editing history.
- `stock` and `feed` CLI commands with `--json` mirroring text
  output, stock health check, and `metrics.stock` in health reports.
- Livery contracts (migrations 25-29): contracts (`CON-` refs) with
  real owner/horse foreign keys, co-owner rule, packages
  (full/part/grass/retirement/rehab), monthly price in USD cents,
  and a draft/active/suspended/notice/ended/cancelled lifecycle
  with one live contract per horse; only active/notice bill.
- Dated contract changes (package/price/notice/end) with pending
  apply-due and supersede, notice-period enforcement with audited
  waiver, and half-up proration splitting at month/change bounds.
- Included service extras, deposits with itemized deductions and
  over-return conflicts, and a document register with SHA-256.
- `contract` CLI group with `--json` mirroring text, livery health
  check, and `metrics.livery` in health reports. Guide:
  `docs/livery.md`.
- Pricing and billing (migrations 30-34): versioned price list,
  invoices (`INV-` refs) with exact integer USD-cent line arithmetic
  (qty x100, discount/tax basis points stored per line, half-up
  rounding), and totals summed from lines. `contract_id` is a plain
  integer, no foreign key yet.
- Idempotent monthly livery generation prorated per calendar-month
  segment (leap February included), issue with explicit terms
  (invoice, argument, or `billing_terms_days` setting; no silent
  default), and void guards (issued invoices need zero live payments
  plus a credit note for the balance).
- Payments (`PAY-` refs, `recorded -> cleared -> bounced`) allocated
  against balances in `BEGIN IMMEDIATE` transactions, overpayment to
  credit only with `--to-credit`, and bounce reopening the balance.
- Credit notes (`CRN-` refs) with allocations, owner statements
  whose balance equals the sum of its parts, overdue sweep, late
  fees as separate draft invoices (bp per started 30 days, explicit
  cap), allow-listed billing settings, and `price` / `invoice` /
  `payment` / `credit` / `billing` CLI commands with `--json`
  mirroring text, billing health check, and `metrics.billing`.
  Guide: `docs/billing.md`.
- Visits and health records (migrations 40-44): professionals
  (`PRO-` refs) with unique normalized email and archive guard,
  visits (`VIS-` refs) with scheduled/confirmed/completed lifecycle,
  half-open overlap checks for horse and professional, reschedule
  as cancel plus linked replacement, and completion cost in USD
  cents with explicit `--bill` recording a `pending_invoice` amount.
- Append-only health events with severity 1-5 and optional visit
  link; vaccination and worming programmes on one shared engine,
  where recording a dose advances the next due date from the given
  date (no drift debt), worming dose-per-kg in integer arithmetic,
  and due lists with an inclusive window boundary.
- `pro`, `visit`, `vacc`, and `worm` CLI commands plus
  `health event|due|metrics` nested under the existing `health`
  command (bare `health` still reports system health), all
  `--json`-mirrored and actor-audited; `health_records` check and
  `metrics.health_records` in health reports.
- Lessons and instructors (migrations 45-49): instructors (`INS-`
  refs) with hourly USD-cent rates and an active/inactive lifecycle,
  lesson types by code (duration, price, rider cap, tax bp), and
  lessons (`LES-` refs) with price/tax/duration/hourly snapshots.
- Lesson booking in one `BEGIN IMMEDIATE` transaction re-checking
  rider capacity and half-open instructor/horse overlap; archived
  owners and retired/deceased horses cannot book; terminal lessons
  are immutable except notes.
- Prepaid lesson packages (`PKG-` refs): credits reserved at
  booking, consumed on completion/no-show, refunded on cancellation
  at least 24h before start, forfeited inside 24h unless waived
  with a reason; expired credits are unusable.
- `instructor` and `lesson` CLI commands (add/list/show/activate/
  deactivate/pay; type set/list/show; book/add-rider/cancel/
  complete/no-show/note/list/metrics; package sell/balance/list)
  with `--json` mirroring text output, lessons health check, and
  `metrics.lessons` in health reports. Guide: `docs/lessons.md`.
- Arena bookings (migrations 50-54): arenas (`ARE-` refs) with
  surface, indoor flag, and horse capacity; hourly rates by
  purpose in USD cents plus tax bp; bookings (`ABK-` refs) with
  fee/tax snapshots, a held -> confirmed -> completed lifecycle,
  and a 48h hold expiry sweep.
- Half-open overlap checked in one `BEGIN IMMEDIATE` transaction
  across live bookings, active blocks (`BLK-` refs), and lessons
  linked via `lesson book --arena` (the `lesson_arena` link
  table); capacity is advisory for schooling and a hard cap for
  lesson/clinic/event purposes.
- Weekly booking series (`SER-` refs) materializing confirmed
  bookings atomically, with `--skip-conflicts` reporting every
  skipped date; cancelling a series cancels its live bookings.
- `arena` CLI group (add/list/show/maintenance/reopen/retire;
  rate set/list; book/bookings/booking/confirm/complete/cancel/
  sweep-holds; block add/list/show/cancel; series create/list/
  show/cancel; timetable; metrics) with `--json` mirroring text
  output, arena health check, and `metrics.arena` in health
  reports. Guide: `docs/arena.md`.


## [0.1.0] - 2025-06-07

### Added

- Package scaffold with `pyproject.toml`, MIT license, editorconfig,
  CI (ruff, format, mypy strict, duplication, hygiene, secrets,
  coverage, pip-audit on Python 3.10-3.12), Dockerfile, and compose.
- Typed errors with stable codes and exit codes 0-7.
- Environment configuration (`HOOFLINE_*`) with loud validation.
- SQLite store: WAL, foreign keys, busy timeout, `0600` file,
  explicit `BEGIN IMMEDIATE` transactions, bound parameters.
- Numbered migrations, foundation block: users, hash-chained audit
  log, settings; checksum drift is detected on every run.
- Shared validation, record metadata, pagination, and sort helpers.
- Structured JSON logging to stderr, in-process metrics, and health
  checks (database integrity, schema version, disk space).
- CLI skeleton: `init`, `health`, `healthcheck`, `version`, with
  `--db` and `--json` globals and actor-attributed init.
- Repository check tools: duplication, hygiene, and secrets.
