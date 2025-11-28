# Reports & analytics (migrations 90-94)

Saved report definitions, persisted runs, KPI snapshots, arrears
ageing, and occupancy/revenue analytics over the operational
domains. Money is integer USD cents; percentages are integer basis
points (bp) and always print with their numerator and denominator,
never as a bare percent. A zero denominator yields `value_bp: null`,
never a fabricated 0%.

The same `report` tree also carries the access-block KPI
commands (migration 82, see `docs/access-reports.md`): analytics
payloads include the inclusive-period KPI fields beside the
half-open analytics rows/KPIs, `--save --actor NAME` freezes that
KPI snapshot, and `report arrears|snapshots|snapshot` serve the
older snapshots. Report mutations require `report.snapshot`.

## Saved definitions (90)

A definition has a unique `code`, an `RPT-` ref, a name, one report
kind (`occupancy`, `revenue`, `ageing`, `lessons`, `feed_cost`,
`health`, `staff`, `summary`), and validated JSON params
(`group_by`, `limit_rows` only; unknown keys are rejected loudly,
never ignored).

```bash
hoofline --db yard.db --json report definition set --actor jo \
  --code MONTHLY_OCC --name "Monthly occupancy" --kind occupancy \
  --group-by barn
hoofline --db yard.db report definition list --kind occupancy
hoofline --db yard.db report definition show MONTHLY_OCC
hoofline --db yard.db report definition archive --actor jo MONTHLY_OCC
hoofline --db yard.db report definition reactivate --actor jo MONTHLY_OCC
```

`set` upserts by code. An archived definition refuses edits and
cannot run until reactivated; archiving never deletes its runs.

## Runs (91), run rows (93), ageing entries (94)

```bash
hoofline --db yard.db --json report run MONTHLY_OCC --actor jo \
  --from 2027-01-01 --to 2027-02-01
hoofline --db yard.db report runs list --definition MONTHLY_OCC
hoofline --db yard.db report runs show RUN-XXXXXX
```

Periods are half-open `[from, to)` yard dates. `--as-of` defaults
to the last day inside the period. Executing computes inside one
`BEGIN IMMEDIATE` transaction and persists the run (`RUN-` ref,
kind snapshot, row count, USD-cent total, full result JSON), its
grouped rows, KPI snapshots, and — for ageing — one entry per open
invoice, atomically with the audit entry. A stored run is a
consistent snapshot: later data changes never rewrite it, and
editing the definition never rewrites history. If computation
fails validation, a `failed` run with the error detail is recorded
and the typed error still propagates to the caller.

## Live analytics

The same computations run without a saved definition:

```bash
hoofline --db yard.db --json report occupancy --from 2027-01-01 --to 2027-02-01 --group-by barn
hoofline --db yard.db --json report revenue --from 2027-01-01 --to 2027-02-01 --group-by package
hoofline --db yard.db --json report ageing --from 2027-01-01 --to 2027-02-01 --as-of 2027-03-01
hoofline --db yard.db --json report summary --from 2027-01-01 --to 2027-02-01
```

- **Occupancy**: occupied box-days / available box-days. Available
  counts non-retired boxes times period days; occupied sums each
  assignment's overlap with the period (open assignments run to the
  period end). Group by `barn` or `kind`.
- **Revenue**: issued invoice lines (amount + tax, USD cents) whose
  invoice was issued inside the period; drafts and voids excluded.
  Group by line `code`, `month`, or contract `package`.
- **Ageing**: open balances (`total - paid - credited > 0` on
  issued/part-paid/overdue invoices) bucketed by days past
  `due_on` at the as-of date: `not_due`, `days_0_30`, `days_31_60`,
  `days_61_90`, `days_90_plus` (boundaries inclusive). Group by
  `bucket` (default) or `owner`. KPIs: total arrears cents and the
  overdue share in bp.
- **Lessons**: completed / settled (completed + cancelled +
  no-show) utilization bp, plus completed-lesson revenue cents.
  Group by `instructor` or `type`.
- **Feed cost**: stock-issue value (each issue line
  `round_half_up(-qty_x100 * unit_cost_cents / 100)`) per resident
  horse-day. Resident horse-days are the current resident count
  times period days — a stated snapshot approximation. Group by
  `item` or `kind`.
- **Health**: resident horses current on both an active vaccination
  programme and an active worming programme (`next_due_on >= as-of`)
  over all resident horses, in bp, with per-programme rows.
- **Staff**: worked/overtime minutes from rota assignments in the
  period and approved-entry pay (`round_half_up(approved_minutes *
  hourly_cents / 60)` per entry). Group by `staff`.
- **Summary**: one headline row per domain above plus every KPI.

An unsupported `group_by` for a kind is a validation error, never
silently ignored.

## KPI snapshots (92)

Every run snapshots its KPIs (`KPI-` refs) with metric, period,
as-of date, numerator, denominator, `value_bp` and/or
`value_cents`, and unit (`bp`, `cents`, `count`, `minutes`,
`cents_per_day`). Headline KPIs can also be snapshotted outside a
run, which is how a trend series is built:

```bash
hoofline --db yard.db --json report kpi snapshot --actor jo \
  --from 2027-01-01 --to 2027-02-01
hoofline --db yard.db report kpi list --metric occupancy_bp
hoofline --db yard.db report kpi show KPI-XXXXXX
```

## Health and metrics

`hoofline health` gains a `reports` check and
`metrics.reports` counters (also exported by `hoofline metrics` as
`hoofline_reports_*` gauges): definitions/runs by kind and status,
run rows, KPI snapshots by unit, ageing entries and balance cents.
Broken snapshot invariants are a health error — a completed run
whose `row_count` disagrees with its stored rows, a KPI with zero
denominator carrying a bp value, or an ageing entry in the wrong
bucket for its run's as-of date. Failed runs are a warning.
`hoofline report metrics` prints the same counters directly.
