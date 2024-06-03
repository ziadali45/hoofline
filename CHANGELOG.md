# Changelog

All notable changes to Hoofline are documented here. The format
follows Keep a Changelog, and versions follow Semantic Versioning.

## [Unreleased]

### Added

- Owners and contacts (migrations 10-14): person/business owners
  (`OWN-` refs) with legal-name rules, unique normalized email,
  E.164-ish phone, and a prospect/active/suspended/archived lifecycle
  guarded by open contracts and unpaid invoices.
- Owner contacts with exactly one primary per channel, addresses with
  ISO-2 country, prioritized emergency contacts, and pinned notes.
- `owner` CLI group: add/show/list/update/activate/reactivate/
  suspend/archive plus contact/address/emergency/note subcommands,
  all `--json`-mirrored and actor-audited; owners health check.
- Email, phone, and country validators; `SCHEMA_VERSION` export.
- Horses and passports (migrations 15-19): horses with lifecycle
  `expected/resident/away/retired/deceased`, ownership shares in
  basis points summing to exactly 10,000 with one primary owner
  (`owner_id` is a plain integer, no foreign key yet),
  passports with unique 15-digit microchips and a 30-day expiry
  warning, measurements in kg x10 with 1-9 condition scores,
  soft-state flags, and append-only notes.
- `hoofline horse ...` CLI (add/show/list/update, arrive/away/
  return/retire/deceased, owner set-shares, passport set/show,
  measure/flag/note, stats) with `--actor` on mutations and
  `--json` mirroring text output; horse counts feed the `horses`
  health check and health metrics. Guide: `docs/horses.md`.

## [0.1.0] - 2024-12-28

### Added

- Package scaffold with `pyproject.toml`, MIT license, editorconfig,
  CI (ruff, format, mypy strict, duplication, hygiene, secrets,
  coverage, pip-audit on Python 3.10-3.12), Dockerfile, and compose.
- Typed errors with stable codes and exit codes 0-7.
- Environment configuration (`HOOFLINE_*`) with loud validation.
- SQLite store: WAL, foreign keys, busy timeout, `0600` file,
  explicit `BEGIN IMMEDIATE` transactions, bound parameters.
- Numbered migrations, foundation block: users, hash-chained audit
  log, settings; checksum drift is detected on every run.
- Shared validation, record metadata, pagination, and sort helpers.
- Structured JSON logging to stderr, in-process metrics, and health
  checks (database integrity, schema version, disk space).
- CLI skeleton: `init`, `health`, `healthcheck`, `version`, with
  `--db` and `--json` globals and actor-attributed init.
- Repository check tools: duplication, hygiene, and secrets.
