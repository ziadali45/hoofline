# Changelog

All notable changes to Hoofline are documented here. The format
follows Keep a Changelog, and versions follow Semantic Versioning.

## [Unreleased]

### Added

- Stables, paddocks, and turnout (migrations 20–24): boxes with
  derived occupancy, half-open box assignments with overlap checks
  both ways and the isolation-flag rule, paddocks with hard horse
  capacity, turnout groups, and out/in sessions with member
  snapshots and per-horse overlap checks. `horse_id` is a plain
  integer until the horses domain lands (see `docs/yard.md`).
- Yard CLI (`box`, `paddock`, `turnout`, `yard`) with `--actor` on
  mutations, `--limit/--offset/--sort` lists, and `--json` mirroring
  text fields; occupancy snapshot (numerator/denominator/basis
  points), yard metrics counters, and a `yard` health check with
  invariant-violation detection in the top-level health report.

## [0.1.0] - 2026-12-28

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
