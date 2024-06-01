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
