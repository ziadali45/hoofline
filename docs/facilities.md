# Facilities and maintenance

Group 19 of the Hoofline build: migrations 105-109, the facility
service modules (`hoofline.facility_assets`,
`hoofline.facility_contractors`, `hoofline.facility_work`,
`hoofline.facility_inspections`, `hoofline.facility_costs`,
`hoofline.facility_report`, shared helpers in
`hoofline.facility_common`, re-exported by the
`hoofline.facilities` facade), and the `facility` CLI commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 105 | `facility_assets` | Assets (`AST-` refs): buildings, fencing, surfaces, plant |
| 106 | `facility_contractors` | Contractors (`CTR-` refs) with insurance expiry |
| 107 | `facility_work_orders` | Work orders (`WOR-` refs) against one asset |
| 108 | `facility_inspections` | Inspections (`INSP-` refs), one live per asset+kind |
| 109 | `facility_costs` | Costs (`CST-` refs) in integer USD cents |

Money is always integer USD cents; no floats. Every mutation
needs an `--actor`, runs in one `BEGIN IMMEDIATE` transaction,
and writes an audit entry in the same transaction. Invalid
input raises a typed error (validation 2, not found 3,
conflict 4); nothing is silently clamped or defaulted.

## Assets

Kinds: `building|fencing|plumbing|electrical|machinery|surface|other`.
Condition: `good|fair|poor|unsafe`. Status:
`active|maintenance|out_of_service|retired`. An asset records
its location, installed date, purchase and replacement cents,
and an optional inspection interval of 1-3650 days.

- `unsafe` and `out_of_service` are coupled: an unsafe asset is
  out of service (or retired) and always carries a status note
  saying why. Creating or regrading to `unsafe` requires the note.
- Leaving `unsafe` lands in `maintenance`, never straight back
  to `active`; a person returns it to service explicitly.
- Retiring is refused while live work or a scheduled inspection
  exists, and a retired asset's condition is frozen.

## Contractors

Trades mirror the asset kinds plus `general`. Status:
`active|suspended|archived`. Email is unique when present;
phone is `+` followed by 7-15 digits. The hourly rate is USD
cents. Insurance expiry and licence number are recorded so
assignment can gate on cover (below).

- Archiving is refused while live work is assigned; suspending
  is allowed, and health then flags the assigned work.
- An archived contractor is frozen: no insurance renewal, no
  new costs, no assignment.

## Work orders

Priority: `low|normal|high|urgent`. Status:
`open|scheduled|in_progress|on_hold|completed|cancelled`.
A work order names one asset, a title, a due date, and an
estimated cost in cents. Retired assets take no new work.

- Assigning (or rescheduling) requires an active contractor
  whose insurance covers the scheduled day, and the scheduled
  day must not follow the due day. Unassigning returns the
  order to `open` and clears contractor and schedule.
- Starting stamps `started_at` once and parks an active asset
  in `maintenance`. Holding needs a reason; resuming keeps the
  original start stamp.
- Completing needs a note and a completion time not before the
  start. Cancelling needs a reason. Either releases the asset
  back to `active` when no other job is in progress or on hold
  and the asset is not unsafe.
- The view joins asset and contractor labels and reports
  recorded actual cents, variance against the estimate,
  `over_estimate`, whether insurance covers the due day, and
  an overdue flag for a given `--today`.
- Listing filters by status, priority, asset, contractor, and
  `--overdue-on`; sorts are bounded and validated.

## Inspections

Kinds: `routine|safety|insurance|post_repair|other`. Status:
`scheduled|completed|cancelled`. Results: `pass|fail|advisory`.
At most one scheduled inspection per asset and kind, held by a
partial unique index; retired assets take no new inspections.

- `pass` and `advisory` schedule the next due date from the
  asset's interval. Advisory requires findings and downgrades
  a `good` asset to `fair`.
- `fail` requires findings, marks the asset `unsafe` and
  `out_of_service` with the findings as its status note, and
  leaves the cycle due immediately. With `--raise-work` it
  also raises follow-up work in the same transaction: urgent
  for safety inspections, high otherwise, due seven days after
  completion. Only a failed inspection can raise work.
- A passing inspection can clear an unsafe asset back to
  `fair`/`maintenance`.
- The next-due cycle: no interval means no cycle; never
  inspected means installed date plus interval; a last fail is
  due on its completion day; otherwise the stored next due
  date (or completion plus interval) applies.

## Costs

Kinds: `labour|materials|hire|permit|other`. Status:
`recorded|voided`. A cost is a positive cent amount pinned to
one asset, optionally to the work order and contractor that
caused it, with an incurred date, description, and optional
invoice reference.

- Asset, work order, and contractor must agree: a cost on a
  work order inherits its contractor when none is named, and
  naming a different contractor is a conflict.
- Cancelled work and archived contractors take no new costs.
- Voiding needs a reason, keeps the row, and excludes it from
  work actuals and spend totals; the voided total is reported
  separately so corrections stay visible.
- Listing filters by status, kind, asset, work, contractor,
  and an inclusive incurred window.

## Reports, metrics, health

- `facility overdue --today YYYY-MM-DD`: live work past due,
  scheduled inspections past their day, assets whose periodic
  cycle has lapsed, unsafe assets, and active contractors
  whose insurance is missing, expired, or expires within
  30 days. Each group carries its count.
- `facility spend --from YYYY-MM-DD --to YYYY-MM-DD`: recorded
  total and count in the inclusive window, grouped by kind,
  asset, and contractor, plus the voided total.
- `facility metrics`: totals and counts by status/kind/
  condition/priority, urgent open work, failed inspections,
  recorded/voided cents, estimated open cents, and invariant
  counters (cost link mismatches, double live inspections,
  live work on retired assets, unsafe assets in service,
  assigned non-active contractors, insurance gaps). Metrics
  also surface under `metrics.facilities` and in Prometheus.
- `facility health --today YYYY-MM-DD`: missing tables or a
  broken invariant is an error; overdue, lapsed, unsafe, or
  insurance attention is a warning; otherwise ok. It is part
  of the aggregate health checks.

## CLI

```text
facility asset add|show|list|status|condition
facility contractor add|show|list|status|insurance
facility work add|show|list|assign|unassign|start|hold|complete|cancel
facility inspection schedule|show|list|complete|cancel
facility cost add|show|list|void
facility overdue [--today] | spend --from --to | metrics | health [--today]
```

Refs are positional (`facility work assign --actor jo WOR-...`);
mutations require `--actor`. Example:

```bash
hoofline --db yard.db facility asset add --actor jo --kind fencing \
  --name "North fence" --location "Top field" --installed-on 2024-01-15 \
  --purchase-cents 500000 --replacement-cents 700000 \
  --inspection-interval-days 180
hoofline --db yard.db facility overdue --today 2026-02-02
```
