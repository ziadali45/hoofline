# Owner portal

Migrations 95-99 add owner self-service: hashed, scoped, expiring
tokens (`PTK-` refs), scoped views of exactly one owner's data, and
requests (`PRQ-` refs) with staff approvals. No hosted portal and no
network listener: the CLI is the surface, the raw token the credential.

## Tokens

Staff issue tokens for active owners only:

```bash
hoofline --db yard.db portal token issue --actor jo --owner OWN-XXXXXX \
  --label phone --scope profile --scope horses --scope invoices --ttl-days 30
```

- The raw token (`hpt_...`) is printed **once**, at issue and at
  rotation. Only its SHA-256 hash is stored; list/show views never
  carry the hash or the raw token, and a database leak yields no
  usable credential.
- Scopes are `profile`, `horses`, `invoices`, `contracts`, and
  `requests`. Duplicates/unknown scopes are validation errors, never
  silently dropped; sets are reported in canonical order.
- `--ttl-days` is 1-365 (default 30). Expiry is enforced at
  authentication (dead at its `expires_at` instant);
  `portal token expire --actor jo` sweeps past-expiry tokens to
  `expired` so counts stay honest.
- `portal token revoke --actor jo PTK-XXXXXX --reason "lost phone"`
  is immediate and permanent. `portal token rotate` revokes and
  reissues (same label/scopes, one transaction, new raw token once);
  rotating a revoked/expired token conflicts -- issue fresh instead.
- A suspended or archived owner loses portal access immediately,
  even while a token is unexpired.
- Every attempt is access-logged (allowed/denied, stable reason:
  `unknown_token`, `revoked`, `expired`, `owner_not_active`,
  `missing_scope`), never with the raw token; see `portal access
  list`. Denials are typed `permission_denied` errors (exit 5).

## Scoped views

```bash
hoofline --db yard.db portal view --token hpt_... --scope horses
```

Each view requires its scope and queries strictly by the token
owner's id, so another owner's data can never appear.

- `profile`: owner record, contacts, addresses.
- `horses`: horses the owner holds a share in (share bp, primary).
- `invoices`: non-draft invoices; `outstanding_cents` (total - paid
  - credited) summed over open ones. Money is integer USD cents.
- `contracts`: livery contracts with horse, package, monthly cents,
  and the live monthly total.
- `requests`: the owner's latest 50 requests with pending count.

## Requests and approvals

```bash
hoofline --db yard.db portal request create --token hpt_... \
  --kind horse_care --subject "Extra hay" --body "Hay net at night" \
  --horse HRS-XXXXXX --amount-cents 1500
hoofline --db yard.db portal request list --status pending
hoofline --db yard.db portal request decide --actor jo PRQ-XXXXXX \
  --decision approved --note "Hay net added"
```

- Kinds: `contact_update`, `horse_care`, `visit`, `lesson`,
  `contract_change`, `other`. `--amount-cents` is optional integer
  USD cents (never negative, never a float).
- A named horse must be one the owner holds a share in; another
  owner's horse reads as not found, so refs cannot be probed.
- Lifecycle is explicit: `pending -> approved | rejected |
  cancelled`, and terminal states never move again (conflict).
  Decisions and cancellations require a note/reason and stamp
  `decided_by`/`decided_at`. Owners cancel/comment on their own
  requests with `cancel-own`/`comment-own`; another owner's request
  reads as not found. Staff use `decide`/`cancel`/`comment` with
  `--actor`.
- Every transition and comment appends an event
  (`portal request events PRQ-XXXXXX`) and an audit entry in the
  same `BEGIN IMMEDIATE` transaction. Owner writes audit under the
  owner's ref as actor. Authentication is checked inside the write
  transaction, so revoking a token cannot race a submission.
- `portal request mine --token ...` lists the owner's requests;
  `portal request list` is the staff queue (filter by status, kind,
  owner).

## Health and metrics

`hoofline health` gains a `portal` check and `metrics.portal`
counters (also flattened into `hoofline metrics` as `portal_*`):
tokens by status/scope, past-expiry and expiring-within-7-days
counts, token uses, requests by status/kind, pending amount in USD
cents, and access allowed/denied. Broken invariants (a token with
no scopes, a bad hash length, a decided request without a decider,
a request whose token belongs to another owner) are health errors;
active-but-past-expiry tokens warn until the expiry sweep runs.

## Security notes

Treat a raw token like a password: it appears in shell history when
passed with `--token`, so prefer short TTLs, narrow scopes, one
token per device/label, and rotation on suspicion. The access log
records who was denied and why, which is the first place to look
when an owner reports trouble -- and the raw token itself is never
in the database, the log, or the audit chain.
