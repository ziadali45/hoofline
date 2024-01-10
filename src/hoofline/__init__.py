"""Hoofline: equestrian yard and livery stable operations.

The package is layered: ``errors`` and ``validation`` at the bottom,
``config`` and ``store`` above them, ``schema`` migrations beside the
store, and domain services plus the CLI on top. Nothing in a lower
layer imports from a higher one.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
