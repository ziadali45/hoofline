#!/usr/bin/env python3
"""Entry point: see checks.scan_secrets_file."""

from checks import scan_secrets_file as scan_file
from checks import secrets_main as main

__all__ = ["main", "scan_file"]

if __name__ == "__main__":
    raise SystemExit(main())
