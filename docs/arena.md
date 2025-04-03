# Arena bookings

Group 9 of the Hoofline build: migrations 50-54, the arena service
modules (`hoofline.arenas`, `hoofline.arena_bookings`,
`hoofline.arena_blocks`, `hoofline.arena_series`,
`hoofline.arena_report`, re-exported by the `hoofline.arena`
facade), and the `arena` CLI commands. Lessons can reserve an
arena too: `lesson book --arena ARE-...` links the lesson through
the `lesson_arena` table (migration 51; a `lessons.arena_id`
column would be dropped by the integrity block's table rebuild
at migration 89, whose checksum is already shipped).

## Model

| Migration | Table | Purpose |
| --- | --- | --- |
| 50 | `arenas` | Arenas (`ARE-` refs): surface, indoor flag, horse capacity, `active\|maintenance\|retired` |
| 51 | `arena_bookings` | Bookings (`ABK-` refs) with fee/tax snapshots and hold expiry; plus `lesson_arena` |
| 52 | `arena_blocks` | Blocks (`BLK-` refs): maintenance, event, closure intervals |
| 53 | `booking_series` | Weekly series (`SER-` refs) materializing confirmed bookings |
| 54 | `arena_rates` | Hourly rate in USD cents plus tax bp per arena and purpose |

Money is integer USD cents and tax is integer basis points; no
floats touch either. Nothing is silently clamped, defaulted, or
skipped: invalid input raises a typed error (validation 2, not
found 3, conflict 4). `arena_bookings.series_id` is a plain
integer because series land in migration 53, after bookings in
51; the service validates it inside the booking transaction.
Owners, arenas, and lessons carry real foreign keys.

## Booking rules

- A booking names an arena, an owner, a half-open interval
  `[starts_at, ends_at)` of 15-720 whole minutes, a purpose
  (`lesson|schooling|clinic|event`), and a rider count. Only
  active arenas take bookings, and archived owners cannot book.
- Overlap is checked across live bookings (`held`, `confirmed`,
  `completed`), active blocks, and lessons linked to the arena,
  inside one `BEGIN IMMEDIATE` transaction. Touching endpoints
  do not conflict; cancelled and expired bookings free the slot.
- The fee is `round_half_up(hourly_cents * minutes / 60)` from
  the arena's rate for the purpose, with tax
  `round_half_up(fee_cents * tax_bp / 10000)`. Hourly rate, fee,
  and tax are snapshots: later rate changes never rewrite a
  booking. Booking a purpose with no rate set is a loud
  not-found error, never a silent zero fee.
