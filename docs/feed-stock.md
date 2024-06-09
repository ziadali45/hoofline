# Feed, hay, and bedding stock

Group 6 of the Hoofline build: migrations 35-39, the stock service
modules (`hoofline.stock`, `hoofline.stock_movements`,
`hoofline.feed_plans`, `hoofline.stock_counts`, re-exported by the
`hoofline.feed` facade), and the `stock` / `feed` CLI commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 35 | `stock_items` | Items (`STK-` refs): kind `feed\|hay\|bedding\|supplement`, unit `kg\|bale\|bag\|scoop`, reorder level, weighted average cost, status |
| 36 | `stock_movements` | Signed movement ledger: `receipt\|issue\|waste\|adjustment` |
| 37 | `feed_plans` | Per-horse plans (`FDP-` refs): `draft -> active -> superseded` |
| 38 | `feed_plan_items` | Plan lines: qty per day and meals per day |
| 39 | `stock_counts` | Physical counts with expected qty and variance |

Quantities are integers in hundredths of the item unit (`*_x100`):
`250` means 2.50 kg. Money is integer USD cents per whole unit.
No floats touch quantities or money, and nothing is silently
clamped, defaulted, or skipped: invalid input raises a typed error
(validation 2, not found 3, conflict 4).

`horse_id` on plans and issue movements is a plain positive integer
reference. The horses domain lands in a parallel migration block,
so this group deliberately does not foreign-key to a table that may
not exist yet.

## Rules

- On-hand is the sum of signed movements and may never go negative.
  Every movement runs in a `BEGIN IMMEDIATE` transaction, re-reads
  on-hand inside that transaction, and appends its audit entry in
  the same commit. Issuing beyond on-hand is a conflict (exit 4)
  and rolls back.
- Receipts recompute weighted average cost in x100 space:
  `round_half_up((old_qty*old_avg + in_qty*in_cost) / (old_qty+in_qty))`.
  Issues, waste, and adjustments are valued at the current average.
- Items move `active -> discontinued`; a discontinued item takes no
  new receipts but can still be issued down to zero. Any other
  transition is a conflict naming the from/to states.
- The reorder list is active items at or below their reorder level;
  equality counts as needing reorder.
- Waste and adjustments require an explanatory note; a zero
  adjustment is rejected.

## Feed plans and daily issue

A plan belongs to one horse, takes effect from a yard-local date,
and holds one line per item (duplicate items are rejected). At most
one plan per horse is `active`: activating a draft supersedes the
previous active plan in the same transaction, with audit entries
for both. `feed plan set` creates and activates in one step.

`feed issue-day --date YYYY-MM-DD` issues one day of feed for every
active plan effective on or before that date. It is idempotent per
(plan, date, item), backed by a partial unique index: a re-run
reports the lines it found in `already_issued` instead of issuing
twice or staying silent. The whole day is one transaction, so
insufficient stock for any line rolls back every line and raises a
conflict naming the item. The result reports each issued line, its
movement id, and `total_value_cents` at average cost.

## Stock counts

`stock count` records a physical count with the expected quantity
(on-hand at count time) and the variance. A non-zero variance
creates an `adjustment` movement; history is never edited. An exact
count records the count with no movement.

## CLI

Global flags come before the subcommand. Every command supports
`--json`; text output mirrors the JSON fields exactly, with
quantities in x100 and money in USD cents in both. Mutations
require a non-blank `--actor`. List commands take
`--limit/--offset/--sort` with an allow-list of sort fields.

```bash
hoofline --db yard.db stock item add --actor sam --name Oats \
  --kind feed --unit kg --reorder-level-x100 500
hoofline --db yard.db stock receive STK-ABC123 --actor sam \
  --qty-x100 2000 --unit-cost-cents 250
hoofline --db yard.db --json stock on-hand STK-ABC123
hoofline --db yard.db stock reorder
hoofline --db yard.db feed plan set --actor sam --horse-id 7 \
  --effective-from 2026-01-01 --item STK-ABC123:250:2
hoofline --db yard.db feed issue-day --actor sam --date 2026-01-02
hoofline --db yard.db stock count STK-ABC123 --actor sam \
  --counted-qty-x100 1700 --note "weekly count"
hoofline --db yard.db stock metrics
```

Health reporting includes a `stock` check (negative on-hand is an
error; reorder count and on-hand value in USD cents are reported as
detail) and a `metrics.stock` block in the JSON health report.
