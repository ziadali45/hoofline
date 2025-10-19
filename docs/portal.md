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
