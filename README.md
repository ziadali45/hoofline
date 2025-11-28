# Hoofline

Hoofline is a command-line operations system for equestrian yards and
livery stables. It keeps owners, horses, stables, paddocks, livery
contracts, feed stock, professional visits, lessons, staff rotas,
transport, competitions, and tack in one local SQLite database.

The yard office runs it on a single machine or a small server. There is
no hosted service and no network dependency at runtime: the database
file is the system of record, and every mutation is attributed to a
named actor and written to an append-only audit chain.

## Principles

- Money is always integer USD cents. No floats touch money, ever.
- Invalid input fails loudly with a stable error code. Nothing is
  silently clamped, defaulted, or skipped.
- Every mutation names its actor; anonymous writes are rejected.
- Dates and times are stored as ISO 8601 text in UTC unless a record
  explicitly carries a local yard date.
- The schema evolves through numbered, forward-only migrations.

## Status

Foundation release `v0.1.0` plus owners and contacts (migrations
10-14), horses and passports (migrations 15-19), stables, paddocks,
and turnout (migrations 20-24), livery contracts (migrations
25-29), pricing and billing (migrations 30-34), feed stock
(migrations 35-39), visits and health records (migrations 40-44),
lessons and instructors (migrations 45-49), arena bookings
(migrations 50-54), staff rotas (migrations 55-59), transport
and box hire (migrations 60-64), competitions and entries
(migrations 65-69), tack and equipment (migrations 70-74),
notifications and reminders (migrations 75-79), access, reports,
data quality, and audit (migrations 80-84), the integrity
block (85-89) adding foreign keys for cross-block references,
reports and analytics (migrations 90-94), the owner portal
(migrations 95-99), and data portability (migrations 100-104).

Owners: person/business owners with a prospect/active/suspended/
archived lifecycle, exactly-one-primary contacts per channel,
addresses, emergency contacts, and pinned notes, all actor-attributed
and audited. See [docs/owners.md](docs/owners.md).

Horses: lifecycle (`expected/resident/away/retired/deceased`),
ownership shares summing to exactly 10,000 bp, passports with
15-digit microchips, measurements in kg x10, flags, and notes, under
`hoofline horse ...`. See [docs/horses.md](docs/horses.md).

Yard: boxes with derived occupancy and half-open assignments,
paddocks with hard horse capacity, turnout groups, and out/in
sessions with member snapshots, plus occupancy/metrics/health
reporting. See [docs/yard.md](docs/yard.md).

Feed: stock items and a signed movement ledger that can never go
negative, weighted average cost in USD cents, per-horse feed plans
with idempotent daily issue, stock counts with variance adjustments,
reorder lists, and stock health/metrics. See
[docs/feed-stock.md](docs/feed-stock.md).

Livery: contracts (`CON-` refs, real owner/horse foreign keys) with
a draft/active/suspended/notice/ended/cancelled lifecycle, one live
contract per horse, dated package/price changes with proration,
included extras, deposits with itemized deductions, and a document
register, under `hoofline contract ...`. See
[docs/livery.md](docs/livery.md).

Billing: versioned price list, invoices with exact integer-cent
line arithmetic (qty x100, discount/tax bp, half-up rounding),
idempotent monthly livery generation prorated per calendar month,
payments with overpayment-to-credit and bounce reopening, credit
notes with allocations, owner statements, overdue sweep, and late
fees as their own invoices. See [docs/billing.md](docs/billing.md);
`contract_id` there is a plain integer with no foreign key yet.

Health: professionals (`PRO-` refs), visits (`VIS-` refs) with a
scheduled/confirmed/completed lifecycle, half-open overlap checks
for horse and professional, completion cost in USD cents with
explicit billing, append-only health events with severity 1-5, and
vaccination/worming programmes whose due dates advance from the
given date. See [docs/visits-health.md](docs/visits-health.md),
including the `pending_invoice` note.

Lessons: instructors with hourly rates, lesson types with rider
caps, booking with price/tax/duration snapshots and half-open
instructor/horse overlap checks in one `BEGIN IMMEDIATE`
transaction, prepaid packages whose credits are reserved at booking
and refunded/forfeited under the 24h cancellation rule, and
per-lesson instructor pay accrual. See
[docs/lessons.md](docs/lessons.md).

Arena: arenas with surface/indoor/capacity, hourly rates by
purpose in USD cents, held/confirmed bookings with fee and tax
snapshots and a 48h hold expiry sweep, maintenance/event blocks,
weekly series materializing confirmed bookings with an explicit
skip-conflicts report, and a daily timetable merging bookings,
blocks, and arena-linked lessons (`lesson book --arena`). Overlap
is half-open across all three, checked in one `BEGIN IMMEDIATE`
transaction; capacity is advisory for schooling and a hard cap
for lesson/clinic/event. See [docs/arena.md](docs/arena.md).

Rotas: staff (`STF-` refs) with roles, hourly USD-cent rates, and
weekly caps in hundredths of an hour; shift definitions with
unpaid breaks and explicit overnight wrap; dated assignments
(`ROT-` refs) snapshotting window/minutes/rate and checked for
overlap, 11-hour rest, approved leave, and the weekly cap with
explicit overtime; swaps and absences; clock entries whose
approval fixes paid minutes; leave requests (`LVE-` refs); and
per-entry staff pay. See [docs/staff-rotas.md](docs/staff-rotas.md).

Transport: lorries/trailers and travelling hire boxes, bookings
with half-open vehicle/horse/box overlap checks and effective
capacity in one `BEGIN IMMEDIATE` transaction, staff-or-external
driver rules, journey legs in km x10, exact mileage charges split
among horses' primary owners (remainder to the first by ref), and
48h cancellation / no-show fees in basis points. See
[docs/transport.md](docs/transport.md).

Competitions: shows (`CMP-` refs) with classes carrying entry-fee
and capacity, entries (`ENT-` refs) gated on passport coverage and
current vaccination, fee snapshots with tiered withdrawal refunds
(100/50/0%), tied placings, prize recording, and entry fees linked
to owner invoices, under `hoofline competition/class/entry/result
...`. See [docs/competitions.md](docs/competitions.md).

Tack: items (`TAC-` refs, yard- or owner-owned) with condition and
lifecycle moves, one active assignment and one active loan per
item, maintenance and saddle fit checks scheduling the next check
180 days out, loans with overdue tracking, and depreciated-value
reporting over 60 months.

Notifications: rules binding events (invoice due/overdue,
vaccination/worming due, visit/lesson tomorrow, passport expiry,
stock reorder, tack fit/loan, contract notice end) to channels with
lead days; an idempotent sweep queueing `NTF-` messages under a
unique dedupe key; delivery attempts recorded honestly (email/sms/
webhook stay queued with an explicit no-transport reason, never
fake-sent; failures retry +1h/+6h/+24h then go dead); reminder
schedules; and period digests. See
[docs/notifications.md](docs/notifications.md).

Access, reports, data quality, audit: role permissions
(`domain.action` codes, seed matrix, viewer read-only) enforced
by a CLI guard on every mutating command with audited denials;
KPI reports (occupancy, revenue, arrears ageing, lessons, feed
cost, health, staff) always printing numerator, denominator, and
basis points, with immutable snapshots (`RPT-` refs);
data-quality checks that detect and persist issues (`DQI-` refs)
without auto-fixing; and audit list/verify/export over the hash
chain, under `hoofline user/perm/report/dq/audit ...`. See
[docs/access-reports.md](docs/access-reports.md).

Portal: owner self-service tokens (`PTK-` refs) stored only as
SHA-256 hashes -- the raw token prints once at issue/rotation --
scoped to profile/horses/invoices/contracts/requests, expiring and
revocable, with every authentication attempt access-logged; scoped
views of exactly one owner's data; and requests (`PRQ-` refs) with
staff approve/reject/cancel, comments, and an event trail, under
`hoofline portal ...`. See [docs/portal.md](docs/portal.md).

Portability: canonical-JSON export bundles (`EXP-`) with
per-section SHA-256 manifest checksums, verified import that
preserves refs and skips unchanged rows (conflicts reported or
rolled back with `--on-conflict fail`), exact-header CSV
importers for owners and horses (all-or-nothing, idempotent
skips), online backup/restore with read-only verification, and
a rebuildable token search index over owners and horses, under
`hoofline data ...`. See [docs/portability.md](docs/portability.md).

Reports: saved definitions (`RPT-` refs) over occupancy, revenue,
arrears ageing, lessons, feed cost, health compliance, staff
hours, and a summary bundle; persisted runs (`RUN-`) snapshot
grouped rows, KPI snapshots (`KPI-`, numerator/denominator beside
every basis-point value), and per-invoice ageing entries so results
never drift; live analytics under `hoofline report ...`. See
[docs/reports.md](docs/reports.md).

Remaining domain modules land in later slices on this base.

## Quick start

Requires Python 3.10 or newer.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
hoofline --db yard.db init --actor jo
hoofline --db yard.db health
hoofline --db yard.db owner add --actor jo --kind person \
  --display-name "Sam Reed" --status active
hoofline --db yard.db owner list
hoofline version
```

Every command accepts `--db PATH` (or the `HOOFLINE_DB` environment
variable) and `--json` for machine-readable output on stdout. Human
output goes to stdout as plain text; structured logs go to stderr as
JSON, so piping stdout never mixes log lines into data.
`hoofline metrics` exports the health counters in Prometheus text
format. Error tracking is off unless `HOOFLINE_SENTRY_DSN` is set
and the `sentry` extra is installed; events are PII-scrubbed before
sending. Dependencies are pinned in `uv.lock` (`pip install -e .`).

## Exit codes

| Code | Meaning |
| ---- | ------- |
| 0 | success |
| 1 | unexpected internal error |
| 2 | usage or validation error |
| 3 | record not found |
| 4 | conflict with existing state |
| 5 | permission denied |
| 6 | database or storage error |
| 7 | configuration error |

## Architecture

```
src/hoofline/
  errors.py         typed errors, stable codes, exit codes
  validation.py     text/int/money/date/actor validators
  config.py         HOOFLINE_* environment configuration
  records.py        timestamps, references, pagination, sorting
  store.py          SQLite, transactions, hash-chained audit log
  schema/           numbered migrations (foundation 1-9, owners
                    10-14, horses 15-19, yard 20-24, livery 25-29,
                    billing 30-34, feed 35-39, health 40-44,
                    lessons 45-49, arena 50-54, rotas 55-59,
                    transport 60-64, competitions 65-69, tack 70-74,
                    notifications 75-79, access/reports/DQ/audit
                    80-84, integrity FKs 85-89, reports 90-94,
                    portal 95-99, portability 100-104)
  owners.py         owner lifecycle, listing, obligation guard
  owner_details.py  contacts, addresses, emergency contacts, notes
  observability.py  structlog logging, metrics, health checks
  error_tracking.py optional Sentry reporting, PII-scrubbed
  horses.py         horse identity and lifecycle
  horse_queries.py  horse list/show/stats read paths
  horse_records.py  ownership shares and passports
  horse_care.py     measurements, flags, notes
  yard_common.py    shared yard helpers (paging, transitions, audit)
  boxes.py          boxes and derived occupancy
  assignments.py    horse-to-box assignments, overlap rules
  paddocks.py       paddocks and capacity
  turnout.py        turnout groups and membership
  turnout_sessions.py  turnout out/in sessions
  yard_report.py    occupancy, metrics, invariant health
  yard_cli.py       yard argparse wiring and text rendering
  yard_handlers.py  yard command handlers
  stock.py          stock items and shared helpers (35-39)
  stock_movements.py  movement ledger, on-hand, reorder
  feed_plans.py     per-horse plans and daily issue
  stock_counts.py   stock counts and metrics
  feed.py           facade re-exporting the stock surface
  feed_cli.py       stock and feed CLI commands
  contract_common.py shared contract helpers (25-29)
  contracts.py      contract creation, reads, lifecycle
  contract_lifecycle.py notice and ending
  contract_extras.py included service extras
  contract_changes.py dated changes, proration base
  contract_charge.py prorated period charge
  contract_deposits.py deposits and deductions
  contract_documents.py document register
  livery_report.py  livery metrics, invariant health
  livery.py         facade re-exporting the contract surface
  livery_cli.py     contract argparse wiring
  livery_handlers.py contract command handlers
  metrics.py        thread-safe counters and duration samples
  billing_common.py shared billing arithmetic and helpers (30-34)
  pricing.py        versioned price list
  invoices.py       invoice/line creation and totals
  invoice_line_ops.py adding explicit/priced lines to drafts
  invoice_queries.py invoice list/show read paths
  invoice_lifecycle.py invoice issue and void
  billing_generate.py monthly livery generation, proration
  payments.py       payment record/clear/bounce allocation
  credits.py        credit notes and allocations
  billing_report.py statement, overdue, late fees, metrics
  billing.py        facade re-exporting the billing surface
  billing_cli.py    price/invoice/payment/credit/billing parsers
  billing_handlers.py price/invoice handlers and dispatch
  billing_report_handlers.py payment/credit/report handlers
  health_common.py  shared health helpers (40-44)
  professionals.py  farriers, vets, dentists, physios
  visits.py         visit scheduling, overlap, lifecycle
  visit_completion.py  completion, billing, reschedule
  health_events.py  append-only per-horse health events
  programmes.py     vaccination/worming programme engine
  programme_queries.py  programme due lists and dose history
  vaccinations.py   vacc/worm wrappers over the engine
  health_metrics.py combined due list, metrics, health check
  health_records.py facade re-exporting the health surface
  health_cli.py     pro/visit/vacc/worm/health parsers
  health_handlers.py  pro/visit/health-record CLI dispatch
  programme_handlers.py  vacc/worm CLI dispatch
  lesson_common.py  shared lesson helpers (45-49)
  instructors.py    instructor identity, rate, lifecycle
  lesson_types.py   lesson types by code
  lessons.py        booking, riders, overlap/capacity checks
  lesson_lifecycle.py complete/no-show/cancel, notes, listing
  lesson_packages.py prepaid credits, reserve/refund
  lesson_report.py  instructor pay, metrics, health invariants
  lesson.py         facade re-exporting the lesson surface
  lessons_cli.py    instructor/lesson CLI parsers
  lessons_handlers.py instructor/lesson CLI dispatch
  arena_common.py   shared arena helpers (50-54)
  arenas.py         arena identity, lifecycle, hourly rates
  arena_bookings.py hold/confirm/complete/cancel, hold sweep
  arena_blocks.py   maintenance/event/closure blocks
  arena_series.py   weekly series, materialized bookings
  arena_report.py   booking list, timetable, metrics, health
  arena.py          facade re-exporting the arena surface
  arena_cli.py      arena CLI parsers
  arena_handlers.py arena CLI dispatch
  rota_common.py    shared rota helpers (55-59)
  rota_views.py     assignment/leave/entry row views
  staff.py          staff identity, role, rate, weekly cap
  shifts.py         shift definitions, overnight windows
  rota_assignments.py assignment rules, week view
  rota_changes.py   swaps and absences
  time_entries.py   clock in/out and approval
  leave.py          leave requests and decisions
  rota_report.py    staff pay, metrics, health invariants
  rota.py           facade re-exporting the rota surface
  rotas_cli.py      staff/shift/rota/leave CLI parsers
  rotas_handlers.py staff/shift/rota/leave CLI dispatch
  transport_common.py shared transport helpers (60-64)
  vehicles.py        lorries/trailers, plates, rates, lifecycle
  hire_boxes.py      travelling boxes, daily rate, lifecycle
  transport_bookings.py booking, capacity/overlap, add horse/box
  transport_legs.py  journey legs in km x10
  transport_charges.py mileage charge, owner split, finalize
  transport_lifecycle.py confirm/start/complete/cancel/no-show
  transport_report.py manifest, metrics, health invariants
  transport.py       facade re-exporting the transport surface
  transport_cli.py   vehicle/hire-box/transport CLI parsers
  transport_handlers.py vehicle/hire-box/transport dispatch
  competition_common.py shared competition helpers (65-69)
  competitions.py   competition creation, lifecycle, cancel
  competition_classes.py class fee/capacity and listing
  competition_entries.py entry gates, withdrawal refunds
  competition_results.py placings, ties, prize recording
  competition_fees.py fee totals and invoice linking
  competition_report.py metrics and health invariants
  competition.py    facade re-exporting the competition surface
  competitions_cli.py competition/class/entry/result parsers
  competitions_handlers.py competition CLI dispatch
  tack_common.py     shared tack helpers (70-74)
  tack_items.py      tack item lifecycle, condition moves
  tack_assignments.py one active assignment per item
  tack_maintenance.py maintenance and fit checks
  tack_loans.py      loans, returns, overdue tracking
  tack_report.py     overdue work, value, health, metrics
  notify_common.py   shared notification helpers (75-79)
  notify_rules.py    rules by code, enable/disable
  notify_schedules.py reminder schedules, cron-like validation
  notify_queue.py    manual queue, list/show, dedupe insert
  notify_sources.py  one candidate query per event
  notify_sweep.py    idempotent sweep, schedule stamping
  notify_delivery.py send-pending, retry, suppress, deliveries
  notify_digest.py   period digests with status snapshots
  notify_report.py   metrics, health invariants
  notifications.py   facade re-exporting the notify surface
  notify_cli.py      notify/digest CLI parsers
  notify_handlers.py notify/digest dispatch
  access_common.py  permission catalog, seed matrix (80-84)
  access_users.py   user accounts, roles, last-owner guard
  access_permissions.py seeding, grants, audited denial checks
  access_guard.py   static command-to-permission table
  reports.py        report facade; occupancy/revenue/arrears KPIs
  reports_ops.py    lessons, feed-cost, health, staff KPIs
  report_snapshots.py immutable KPI snapshots (RPT- refs)
  report_common.py  shared report helpers (90-94)
  report_definitions.py saved definitions, archive lifecycle
  report_analytics.py occupancy, revenue, lesson analytics
  report_ageing.py  arrears ageing buckets and entries
  report_ops.py     feed cost, health compliance, staff hours
  report_compute.py kind dispatch and summary bundle
  report_runs.py    runs, KPI snapshots, lists
  report_execute.py execute definitions, persist snapshots
  report_metrics.py metrics, health invariants
  reports_cli.py    report CLI parsers
  reports_handlers.py report CLI dispatch
  dq_checks.py      data-quality checks (detect, never fix)
  dq.py             issue lifecycle (DQI- refs)
  audit_queries.py  audit list/verify/export (EXP- refs)
  access_report.py  access health invariants and metrics
  access.py         facade re-exporting the access surface
  access_cli.py     user/perm/dq/audit parsers
  access_handlers.py access CLI dispatch
  portal_common.py   hashed tokens, principal, access log (95-99)
  portal_tokens.py   issue/list/revoke/rotate/expire, authenticate
  portal_views.py    scoped profile/horses/invoices/contracts views
  portal_requests.py requests, approvals, comments, events
  portal_report.py   metrics, health invariants
  portal.py          facade re-exporting the portal surface
  portal_cli.py      portal CLI parsers
  portal_handlers.py portal dispatch
  cli_common.py     shared rendering/paging/actor CLI helpers
  portability_common.py shared portability helpers (100-104)
  portability_rows.py owner/horse import row validation
  portability_bundle.py export/import bundles, checksums
  portability_csv.py owner/horse CSV importers
  portability_backup.py backup, verify, restore
  portability_search.py search index rebuild and query
  portability_report.py metrics, health invariants
  portability.py    facade re-exporting the portability surface
  portability_cli.py data CLI parsers
  portability_handlers.py data dispatch
  cli.py            argparse commands and exit-code mapping
  cli_owners.py     the `owner` command group
  cli_horses.py     the `horse` command tree
tools/              checks library + duplication/hygiene/secrets CLIs
tests/              pytest suite mirroring the package layout
docs/               per-domain operator guides
```

Remaining domain modules land as services above this
foundation, each with its own migration block.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, quality gates, and
ground rules, [SECURITY.md](SECURITY.md) for the trust boundary, and
[docs/threat-model.md](docs/threat-model.md) for the STRIDE analysis.
Licensed under the [MIT License](LICENSE).
