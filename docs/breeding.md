# Breeding Module

Manages equine breeding programmes within the livery yard: mare
cycles, stallion registers, coverings, foaling records and
resulting foal ownership.

## Domain objects

| Entity               | Table                 | Lifecycle                      |
|----------------------|-----------------------|--------------------------------|
| **Profile**          | breeding_profiles     | active → resting / retired     |
| **Covering**         | coverings             | booked → completed / cancelled |
| **Pregnancy check**  | pregnancy_checks      | one-shot record per exam       |
| **Foaling**          | foalings              | recorded once per birth event  |
| **Foal registration**| foal_registrations    | pending → registered / rejected|

## Invariants

* Each horse may have at most one active breeding profile; the
  profile's role must match the horse's sex.
* A covering links a mare profile and a stallion profile; both
  must be active, and the covering date must fall within each
  profile's availability window.
* A foal registration links a foaling to the resulting foal
  horse, which must already exist via ``horse add``.
* Stud fees are integer USD cents, consistent with the billing
  module's money representation.
* All mutations require the ``breeding.manage`` permission (see
  :mod:`hoofline.access_guard`).

## Programmatic API

The breeding module exposes its operations through the
``hoofline.breeding`` facade:

* ``add_profile`` / ``get_profile`` / ``list_profiles`` / ``set_profile_status``
* ``book_covering`` / ``complete_covering`` / ``cancel_covering``
* ``record_foaling`` / ``record_check``
* ``register_foal`` / ``confirm_registration`` / ``reject_registration``
* ``season_report`` / ``due_report`` / ``breeding_metrics``

## Storage

Breeding tables live in the main SQLite store alongside other
domain data. Migrations for the breeding block start at migration
110 and are checksum-verified like every other block (see
:mod:`hoofline.schema.migrations`).
