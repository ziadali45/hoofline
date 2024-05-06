"""Hoofline: equestrian yard and livery stable operations.

The package is layered: ``errors`` and ``validation`` at the bottom,
``config`` and ``store`` above them, ``schema`` migrations beside the
store, domain services (``owners``, ``owner_details``) above that,
and the CLI (``cli``, ``cli_owners``) on top. Nothing in a lower
layer imports from a higher one.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
