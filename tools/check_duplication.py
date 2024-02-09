#!/usr/bin/env python3
"""Entry point: see checks.find_duplicates."""

from checks import duplication_main as main
from checks import find_duplicates

__all__ = ["find_duplicates", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
