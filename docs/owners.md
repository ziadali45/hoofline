# Owners and contacts

An owner is the person or business responsible for horses, contracts,
and invoices. Owners are created with migrations 10-14 (owners,
contacts, addresses, emergency contacts, notes) and are referenced as
`OWN-XXXXXX`.

## Rules

- `kind` is `person` or `business`. A business must have a
  `--legal-name`; a person must not set one. Violations are rejected,
  never ignored.
- Email is stored lower-case and is unique across owners when present.
  It must contain exactly one `@` and a dotted domain.
- Phone numbers are E.164-ish: `+` followed by 7-15 digits, the first
  digit non-zero. National-format numbers are rejected.
- Status moves only along `prospect -> active -> suspended -> active`
  and `active|suspended -> archived`. Archived is terminal: every
  later mutation, including contacts and notes, is a conflict.
- Suspending or archiving an owner with an active contract or an
  unpaid invoice is a conflict (exit 4). The guard activates when the
  contract and billing tables land in later groups.
- Every mutation requires `--actor` and writes an audit entry in the
  same transaction (`owner.add`, `owner.suspended`, ...).

## Commands

Global flags come first: `hoofline --db yard.db --json owner list`.

```bash
hoofline --db yard.db owner add --actor jo --kind person \
  --display-name "Sam Reed" --email sam@example.com \
  --phone +442071234567 --status prospect
hoofline --db yard.db owner add --actor jo --kind business \
  --display-name "Acme Livery" --legal-name "Acme Ltd" --status active
hoofline --db yard.db owner show OWN-ABC123
hoofline --db yard.db owner list --status active --kind person \
  --search sam --sort=-display_name --limit 50 --offset 0
hoofline --db yard.db owner update OWN-ABC123 --actor jo \
  --display-name "Sam R" --clear-phone
hoofline --db yard.db owner activate OWN-ABC123 --actor jo
hoofline --db yard.db owner suspend OWN-ABC123 --actor jo --reason "late payer"
hoofline --db yard.db owner reactivate OWN-ABC123 --actor jo
hoofline --db yard.db owner archive OWN-ABC123 --actor jo
```

`--sort` accepts `display_name`, `created_at`, `ref`, or `status`;
prefix with `-` for descending, written `--sort=-ref` so the shell and
argparse do not read it as a flag. `--json` output mirrors the text
fields exactly; lists return `items`, `total`, `limit`, `offset`, and
`has_more`.
