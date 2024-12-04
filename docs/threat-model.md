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
   Dependencies are pinned in `uv.lock`, audited in CI
   (`pip-audit` over the locked set), and updated via Dependabot.
4. **Network.** None at runtime by default. Setting
   `HOOFLINE_SENTRY_DSN` crosses this boundary deliberately:
   scrubbed error events leave the machine (see below).
