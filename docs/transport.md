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
