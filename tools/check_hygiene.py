#!/usr/bin/env python3
"""Entry point: see checks.check_hygiene_file."""

from checks import check_hygiene_file as check_file
from checks import hygiene_main as main

__all__ = ["check_file", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
