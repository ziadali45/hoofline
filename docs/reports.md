# Reports & analytics (migrations 90-94)

Saved report definitions, persisted runs, KPI snapshots, arrears
ageing, and occupancy/revenue analytics over the operational
domains. Money is integer USD cents; percentages are integer basis
points (bp) and always print with their numerator and denominator,
never as a bare percent. A zero denominator yields `value_bp: null`,
never a fabricated 0%.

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
