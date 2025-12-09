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
