# Transport and box hire

Group 11 of the Hoofline build: migrations 60-64, the transport
service modules (`hoofline.vehicles`, `hoofline.hire_boxes`,
`hoofline.transport_bookings`, `hoofline.transport_legs`,
`hoofline.transport_charges`, `hoofline.transport_lifecycle`,
`hoofline.transport_report`, re-exported by the
`hoofline.transport` facade), and the `vehicle` / `hire-box` /
`transport` CLI commands.

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 60 | `vehicles` | Lorries/trailers (`VEH-` refs): capacity, unique plate, base + per-km rates, `active\|maintenance\|retired` |
| 61 | `transport_bookings`, `booking_horses` | Bookings (`TRN-` refs): vehicle, owner, driver, window, purpose, status, rate snapshots; horses per booking |
| 62 | `hire_boxes`, `transport_booking_boxes` | Travelling boxes (`HBX-` refs) rented by the day, attached to bookings with a daily-rate snapshot |
| 63 | `journey_legs` | Route legs in sequence: places, `distance_km_x10`, depart/arrive |
| 64 | `transport_charges` | Finalized per-owner charge rows: `share`, `cancellation_fee`, `no_show_fee`, with the bp used |

Money is integer USD cents; distance is integer tenths of a
kilometre. No float ever touches either. Owners, horses, and users
already exist on this base, so every reference is a real foreign
key. Nothing is silently clamped, defaulted, or skipped: invalid
input raises a typed error (validation 2, not found 3, conflict 4).

## Booking rules

- Booking runs in one `BEGIN IMMEDIATE` transaction that re-checks
  capacity and overlap before inserting, so concurrent bookings
  cannot double-book a vehicle or oversell its stalls. Overlap is
  half-open `[starts_at, ends_at)`: touching endpoints do not
  conflict, and cancelled/no-show bookings free the vehicle, the
  horses, and any hire boxes.
- Effective capacity is the vehicle's `capacity_horses` plus the
  capacity of attached hire boxes. Horses must not exceed it, at
  booking time and when adding a horse later.
- The driver is either a yard user (`--driver USERNAME`) whose role
  is `manager` or `instructor` and who is active, or a named
  external driver (`--external-driver NAME`). Exactly one of the
  two; the database CHECK enforces the same rule.
- Only active vehicles and available hire boxes take new bookings.
  Archived owners and expected/retired/deceased horses cannot
  travel. A vehicle or hire box with live future bookings cannot
  leave `active`/`available`.
- `base_cents`/`per_km_cents` snapshot from the vehicle and each
  hire box's `daily_cents` snapshots at attach time: later rate
  changes never rewrite a booked journey.

## Journey legs

Legs append in sequence while a booking is `requested` or
`confirmed`; once `in_transit` the route is record, not plan, and
legs freeze. A leg must sit inside the booking window and must not
depart before the previous leg arrives. `distance_km_x10` is exact:
125 means 12.5 km.

## Charges and splitting

Total charge, in USD cents:

```
total = base_cents
      + round_half_up(per_km_cents * total_km_x10 / 10)
      + sum(hire box daily_cents snapshot * hire_days)
```

`hire_days` is whole days spanned by the booking window, part-days
rounding up (minimum 1). Mileage rounding is half-up in integers:
12.5 km at 80 cents/km is exactly 1000 cents; 0.1 km at 85
cents/km is 8.5 cents and rounds to 9.

The total splits equally among the booking horses' primary owners
(`horse_owners.is_primary`; a horse without one falls back to the
booking owner). Owners are distinct — one owner with two horses
gets one share — and sorted by owner ref. Each gets `total // n`;
the remainder cents go to the first owner in ref order, so shares
always sum exactly to the total. This remainder rule is
deterministic and documented here on purpose.

Before a terminal state, `transport charge show` is a live preview.
Completion finalizes per-owner `share` rows; cancellation and
no-show finalize fee rows. Finalized rows are the record: reprints
read them and never recompute, even after rate changes.

## Lifecycle and fees

```
requested -> confirmed -> in_transit -> completed
requested|confirmed -> cancelled
confirmed -> no_show
```

Any other pair is a conflict naming the from/to states.

- Cancellation at least 48h before start (exactly 48h counts) is
  free: fee bp 0.
- Cancellation inside 48h charges 5000 bp (50%) of the total.
- No-show charges 10000 bp (100%) of the total.

Fees use the basis-point rule `(total * bp + 5000) // 10000`,
half-up, split among owners like the total. The bp used is stored
on the booking (`fee_bp`) and on each fee row.

## Manifest

`transport manifest TRN-...` is the driver's sheet: vehicle and
plate, driver (staff user or external name), window and purpose,
horses with their primary owners, attached hire boxes, legs in
sequence, total distance (`total_km_x10`), total charge, and the
finalized amount once terminal.

## CLI

Global flags precede the subcommand; `--json` mirrors text fields
exactly, money in USD cents and distance in km x10 in both.
Mutations require `--actor` and are audit-logged in the same
transaction as the change.

```bash
hoofline --db yard.db vehicle add --actor jo --name "Big Lorry" \
  --kind lorry --capacity-horses 4 --plate AB123 \
  --base-cents 5000 --per-km-cents 80
hoofline --db yard.db vehicle list --status active
hoofline --db yard.db hire-box add --actor jo \
  --name "Travelling Box 1" --capacity-horses 2 --daily-cents 1500
hoofline --db yard.db transport book --actor jo \
  --vehicle VEH-ABC123 --owner OWN-ABC123 \
  --starts-at 2027-02-01T08:00:00Z --ends-at 2027-02-01T18:00:00Z \
  --purpose show --horse HRS-ABC123 --horse HRS-DEF456 \
  --external-driver "Rita Fox" --hire-box HBX-ABC123
hoofline --db yard.db transport add-leg TRN-ABC123 --actor jo \
  --from Yard --to Showground --distance-km-x10 125 \
  --depart-at 2027-02-01T08:30:00Z --arrive-at 2027-02-01T10:00:00Z
hoofline --db yard.db transport charge show TRN-ABC123
hoofline --db yard.db transport confirm TRN-ABC123 --actor jo
hoofline --db yard.db transport start TRN-ABC123 --actor jo
hoofline --db yard.db transport complete TRN-ABC123 --actor jo
hoofline --db yard.db transport manifest TRN-ABC123
hoofline --db yard.db transport cancel TRN-ABC123 --actor jo \
  --at 2027-01-31T08:00:00Z --reason rain
hoofline --db yard.db transport metrics
```

List commands take `--limit/--offset/--sort` with allow-listed
sort fields. `vehicle` also has `show`, `activate`, `maintenance`,
`retire`, and `rates`; `hire-box` has `show`, `available`,
`maintenance`, `retire`, and `rate`; `transport` also has `list`,
`show`, `legs`, `add-horse`, `add-box`, `no-show`, and `note`.

## Health and metrics

The top-level health report carries a `transport` check:
overlapping live bookings on one vehicle or horses over effective
capacity are invariant violations (health error). Metrics include
active vehicles, available hire boxes, bookings by status, total
`km_x10`, and finalized charge/fee cents; they export through
`hoofline metrics` as `transport_*` Prometheus gauges.
