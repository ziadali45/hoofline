"""Allow ``python -m hoofline`` as an alias for the console script."""

from hoofline.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
