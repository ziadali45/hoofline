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
* Shoeing cost is integer USD cents, consistent with the billing
  module's money representation.
* Completed visits are immutable; corrections append a new hoof
  note rather than editing the visit.
* All mutations require the ``health.manage`` permission, shared
  with the veterinary and vaccination modules (see
  :mod:`hoofline.access_guard`).

## Programmatic API

The farrier module exposes its operations through the
``hoofline.farrier_*`` modules:

* ``add_cycle`` / ``pause_cycle`` / ``end_cycle`` (shoeing cycles)
* ``schedule_visit`` / ``complete_visit`` / ``cancel_visit``
* ``add_finding`` / ``list_findings`` (hoof condition notes)
* ``add_cost`` / ``list_costs`` (care costs per visit)
* ``record_dental`` / ``list_dentals`` (dental records)

## Storage

Farrier tables are part of the health block in the main SQLite
store. Migrations are checksum-verified like every other block
(see :mod:`hoofline.schema.migrations`).
