# Feed, hay, and bedding stock

Group 6 of the Hoofline build: migrations 35-39, the
`hoofline.feed` service, and the `stock` / `feed` CLI commands.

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
