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

## Contacts, addresses, emergency contacts, notes

Each channel (`email`, `phone`) has exactly one primary contact per
owner. The first contact on a channel must be `--primary`; adding a
second primary is a conflict, so use `set-primary` to swap. Removing
the primary while other contacts remain on that channel is also a
conflict. `--primary`/`--no-primary` and `--pinned`/`--no-pinned`
must always be stated explicitly.

```bash
hoofline --db yard.db owner contact add OWN-ABC123 --actor jo \
  --channel email --value sam@example.com --primary
hoofline --db yard.db owner contact add OWN-ABC123 --actor jo \
  --channel email --value sam@work.example.com --no-primary --label work
hoofline --db yard.db owner contact list OWN-ABC123 --channel email
hoofline --db yard.db owner contact set-primary OWN-ABC123 2 --actor jo
hoofline --db yard.db owner contact remove OWN-ABC123 1 --actor jo

hoofline --db yard.db owner address add OWN-ABC123 --actor jo \
  --label billing --line1 "1 Stable Lane" --city York \
  --postcode "YO1 1AA" --country GB
hoofline --db yard.db owner address list OWN-ABC123
hoofline --db yard.db owner address remove OWN-ABC123 1 --actor jo

hoofline --db yard.db owner emergency add OWN-ABC123 --actor jo \
  --name "Kim Reed" --relation sister --phone +442071234569 --priority 1
hoofline --db yard.db owner emergency list OWN-ABC123
hoofline --db yard.db owner emergency remove OWN-ABC123 1 --actor jo

hoofline --db yard.db owner note add OWN-ABC123 --actor jo \
  --body "Prefers email invoices" --pinned
hoofline --db yard.db owner note list OWN-ABC123 --limit 50 --offset 0
```

Address labels are `home`, `billing`, `yard`, or `other`; country is
an ISO-2 code stored upper-case. Emergency priority is unique per
owner and lists in priority order. Notes list pinned first, then
newest. `owner show` returns the owner plus contacts, addresses,
emergency contacts, and the first page of notes in one payload.

Exit codes follow the global table: 2 validation, 3 not found,
4 conflict, 6 storage (including running owner commands before
`init` has applied migration 14).
