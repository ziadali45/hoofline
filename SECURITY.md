# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately to the maintainer
instead of opening a public issue. Include the Hoofline version
(`hoofline version`), the command that triggers the problem, and a
minimal reproduction against a throwaway database. Do not include a
real yard database or real owner data in a report.

## Supported versions

Only the latest release receives security fixes. Hoofline is a local
CLI: there is no hosted service, and the SQLite file is the trust
boundary. Protect it like any other business record:

- The database file is created with `0600` permissions; keep the
  directory it lives in private as well.
- Backups contain the same owner and billing data as the live file.
- Anyone who can run commands as the yard user can read the file;
  use operating-system accounts to separate people, and Hoofline
  roles to separate duties inside the application.
- The audit chain detects edited history, but it is not a substitute
  for filesystem access control.

## Dependencies

CI runs `pip-audit` on every change over the locked dependency set
in `pyproject.toml`; Dependabot proposes updates weekly. Runtime
dependencies are kept minimal on purpose; adding one needs a note
in the pull request explaining what it replaces.

## Threat model

Assets, actors, trust boundaries, STRIDE analysis, abuse cases
(actor spoofing, audit tampering, backup exfiltration), and PII
retention guidance live in [docs/threat-model.md](docs/threat-model.md).
