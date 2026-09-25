# Breeding Module

Manages equine breeding programmes within the livery yard: mare
cycles, stallion registers, coverings, foaling records and
resulting foal ownership.

## Domain objects

| Entity          | Key columns                        | Lifecycle                |
|-----------------|------------------------------------|--------------------------|
| **Mare cycle**  | mare_id, season, heat_start        | recorded → confirmed     |
| **Covering**    | mare_id, stallion_id, date         | scheduled → confirmed    |
| **Foal record** | dam_id, sire_id, foal_id, dob     | pending → registered     |
| **Stallion**    | horse_id, stud_fee, available      | active / suspended       |

## Invariants

* A covering date must fall within the mare's recorded heat window.
* A foal record links dam, sire and the resulting foal horse; the
  foal horse must already exist via ``horse add`` before registration.
* Stud fees are integer pence, consistent with the billing module's
  money representation.
* All mutations require the ``breeding.manage`` permission (see
  :mod:`hoofline.access_guard`).

## CLI commands

```text
hoofline breeding cycle   <mare> --season <year>
hoofline breeding cover   <mare> <stallion> --date <ISO>
hoofline breeding foal    <dam> <sire> <foal> --dob <ISO>
hoofline breeding list    [--season <year>]
hoofline breeding show    <mare>
```

## Storage

Breeding tables live in the main SQLite store alongside other
domain data. Migrations for the breeding block start at migration
110 and are checksum-verified like every other block (see
:mod:`hoofline.schema.migrations`).
