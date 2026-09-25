# Farrier Module

Tracks farrier visits, shoeing schedules and hoof condition for
every horse in the yard.

## Domain objects

| Entity          | Key columns                       | Lifecycle               |
|-----------------|-----------------------------------|-------------------------|
| **Visit**       | horse_id, farrier, date           | scheduled → completed   |
| **Shoeing**     | visit_id, type, cost              | recorded with visit     |
| **Hoof note**   | horse_id, date, condition, notes  | append-only log         |

## Invariants

* Visit dates cannot overlap for the same horse (a horse cannot be
  with two farriers on the same day).
* Shoeing cost is integer pence, consistent with the billing
  module's money representation.
* Completed visits are immutable; corrections append a new hoof
  note rather than editing the visit.
* All mutations require the ``health.manage`` permission, shared
  with the veterinary and vaccination modules (see
  :mod:`hoofline.access_guard`).

## CLI commands

```text
hoofline farrier schedule <horse> --farrier <name> --date <ISO>
hoofline farrier complete <visit-id> --type <hot|cold|trim> --cost <pence>
hoofline farrier note     <horse> --condition <good|fair|poor> --notes <text>
hoofline farrier list     [--horse <name>] [--upcoming]
hoofline farrier show     <visit-id>
```

## Storage

Farrier tables are part of the health block in the main SQLite
store. Migrations are checksum-verified like every other block
(see :mod:`hoofline.schema.migrations`).
