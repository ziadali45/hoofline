# Farrier Module

Tracks farrier visits, shoeing schedules and hoof condition for
every horse in the yard.

## Domain objects

| Entity              | Table              | Lifecycle                       |
|---------------------|--------------------|---------------------------------|
| **Shoeing cycle**   | shoeing_cycles     | active → paused / ended         |
| **Farrier visit**   | farrier_visits     | scheduled → completed/cancelled |
| **Dental chart**    | dental_charts      | draft → finalized / voided      |
| **Dental finding**  | dental_findings    | open → resolved                 |
| **Care cost**       | care_costs         | recorded / voided               |

## Invariants

* Visit dates cannot overlap for the same horse (a horse cannot be
  with two farriers on the same day).
* All costs are integer USD cents, consistent with the billing
  module's money representation.
* Completed visits are immutable; corrections append a new finding
  rather than editing the visit.
* All mutations require the ``health.manage`` permission, shared
  with the veterinary and vaccination modules (see
  :mod:`hoofline.access_guard`).

## Programmatic API

The farrier module exposes its operations through the
``hoofline.farrier_*`` modules:

* ``add_cycle`` / ``pause_cycle`` / ``end_cycle`` (shoeing cycles)
* ``schedule_visit`` / ``complete_visit`` / ``cancel_visit``
* ``add_finding`` / ``list_findings`` (dental findings)
* ``add_chart`` / ``finalize_chart`` / ``void_chart`` (dental charts)
* ``add_cost`` / ``list_costs`` (care costs per visit or chart)

## Storage

Farrier tables occupy migration block 120--124 in the main SQLite
store. Migrations are checksum-verified like every other block
(see :mod:`hoofline.schema.migrations`).
