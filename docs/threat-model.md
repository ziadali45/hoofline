# Threat model

Hoofline is a local CLI over one SQLite file. There is no hosted
service, no network listener, and no account system of its own.
This document records what is worth protecting, who might attack
it, where the trust boundaries are, and which threats are accepted
rather than mitigated. It complements [SECURITY.md](../SECURITY.md).

## Assets

| Asset | Where it lives | Why it matters |
| ----- | -------------- | -------------- |
| Owner PII | `owners`, `owner_contacts`, `owner_addresses`, `emergency_contacts`, `owner_notes` | Names, email, phone, postal addresses of clients |
| Commercial records | `lesson_packages`, lesson prices, stock costs | Money owed, credits, margins |
| Horse records | `horses`, `passports`, `horse_flags`, measurements | Microchip numbers, medical/behaviour flags |
| Audit chain | `audit_log` | Who did what; evidence in disputes |
| Database file | `--db` path / `HOOFLINE_DB` | All of the above in one file, plus WAL sidecars |
| Backups | Operator copies of the database file | Same data, usually weaker protection |
| Sentry DSN | `HOOFLINE_SENTRY_DSN` environment | Lets a holder submit fake error events |

## Actors

- **Yard staff** running the CLI as the yard OS user. Trusted to
  operate, not automatically trusted to rewrite history.
- **Yard manager/owner** with the same OS access plus authority
  over records and backups.
- **Other OS users** on a shared machine. Untrusted.
- **Anyone with a stolen backup, disk, or laptop.** Untrusted.
- **A malicious or careless insider** with shell access who wants
  to hide a change (actor spoofing, audit tampering).
- **Third-party services** only when the operator opts in: Sentry
  (error events) and package indexes at install time.

## Trust boundaries

1. **Filesystem.** The database file is created `0600`; the
   directory holding it must be private. Anyone who can read the
   file has everything — Hoofline has no encryption at rest and
   no per-record access control. OS accounts are the boundary
   between people.
2. **Actor flag.** Every mutation requires `--actor NAME`, but the
   name is unauthenticated free text. It is attribution for honest
   operators, not authentication. Roles in the `users` table
   separate duties inside the application; they do not stop a
   shell user from passing another name.
3. **Process.** Hoofline trusts its own code and dependencies.
   Dependencies are pinned in `pyproject.toml`, audited in CI
   (`pip-audit` over the locked set), and updated via Dependabot.
4. **Network.** None at runtime by default. Setting
   `HOOFLINE_SENTRY_DSN` crosses this boundary deliberately:
   scrubbed error events leave the machine (see below).

## STRIDE analysis

### Spoofing

`--actor` can name anyone. Mitigation is procedural, not
technical: one OS account per person, shell history, and the
audit chain making spoofed entries visible after the fact.
Binding the actor to the OS user is a possible future hardening;
it is not claimed today.

### Tampering

Direct SQLite edits bypass services and audit. Defences: the
hash-chained `audit_log` (each entry links to its predecessor, so
edited or deleted history breaks verification), migration
checksums verified on every run, foreign keys (integrity block
85-89) and CHECK constraints limiting what a tampered row can
look like, and `PRAGMA integrity_check` / `foreign_key_check` in
`hoofline health`. A tamperer with write access can recompute the
whole chain; the chain detects casual edits, not a determined
insider with time. Keep an off-machine backup to compare against.

### Repudiation

Mutations record actor, timestamp, and a detail payload in the
same transaction as the change, so a committed change without an
audit entry should not exist. Anonymous writes are rejected.
Repudiation of *identity* remains possible via actor spoofing
(above); repudiation of *the change happening* is not.

### Information disclosure

The database and backups are plaintext. Controls: `0600` file
permissions, private directory, encrypted backups (operator's
responsibility — see retention below), structured logs that carry
ids and counts rather than owner PII, and Sentry events scrubbed
of PII-shaped keys and email-shaped strings with
`send_default_pii` off. `hoofline metrics` exports counts only.
SQL is parameterized throughout; there is no query surface for
untrusted input beyond CLI arguments validated by typed parsers.

### Denial of service

Local-only, so DoS is mostly accidental: a full disk (health
warns under 10 MiB free), a locked database (`busy_timeout`,
WAL mode), or a corrupt file (integrity check in health).
There is no rate limiting because there is no remote caller.

### Elevation of privilege

No privilege boundary exists inside the process: whoever runs
the CLI can run every command, including `init` migrations.
Separation of duties relies on OS accounts and file permissions.
A future multi-user deployment would need real authentication
before exposing Hoofline beyond one trusted shell.

## Abuse cases

- **Actor spoofing:** staff member books/cancels under a
  colleague's name. Detected only by comparing audit entries with
  shell/OS logs. Accepted until actor binding exists.
- **Audit tampering:** insider edits `audit_log` to hide a refund
  or package-credit change. Single-row edits break the hash
  chain; full-chain recomputation is possible with file write
  access, so periodic off-machine backups are the real control.
- **Backup exfiltration:** a copied `.db` file (or WAL sidecar)
  contains all owner PII. Treat backups as the asset itself.
- **DSN abuse:** a leaked Sentry DSN lets outsiders submit fake
  events and burn quota; it does not grant read access. Rotate
  the DSN if it leaks, and keep it out of shell history and
  version control (`.env` is git-ignored; only `.env.example`
  with a blank DSN is committed).
- **Orphaned references:** pre-85 databases may hold references
  to owners/horses that do not exist. Integrity migrations refuse
  to run over orphan rows and report the count, rather than
  silently dropping or inventing rows.

## Retention and backups

- Owner PII should be kept only while the business relationship
  needs it. Archiving an owner (`owner archive`) ends the
  lifecycle but does not erase contact details; erasure requests
  are an operator procedure today: remove contacts/addresses/
  notes, then vacuum and rotate backups so old copies age out.
- Back up the database file with the same care as the live file:
  encrypted at rest, access-logged where possible, and tested by
  restoring to a throwaway path and running `hoofline health`.
- Keep at least one backup off the yard machine; it is also the
  reference that makes audit-chain tampering detectable.
- Sentry events, when enabled, are retained under the operator's
  Sentry project settings; scrubbing limits them to error shape,
  not owner data.

## Accepted risks

No encryption at rest, no authenticated actor, no in-process
authorization, and no defence against a determined insider with
file write access. These are deliberate for a single-machine
yard tool; each is recorded here so a future hosted or
multi-user variant revisits them explicitly instead of inheriting
them silently.
