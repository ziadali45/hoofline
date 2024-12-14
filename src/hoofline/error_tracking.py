"""Optional Sentry error tracking with PII scrubbing.

Error tracking is off unless ``HOOFLINE_SENTRY_DSN`` is set (see
:mod:`hoofline.config`): with no DSN nothing leaves the machine and
every function here is a no-op. With a DSN set, the ``sentry``
extra must be installed or startup fails loudly with
:class:`ConfigError` instead of silently dropping reports.

Events are scrubbed before sending: ``send_default_pii`` stays off
and :func:`scrub_event` replaces values under PII-shaped keys
(email, phone, names, addresses, credentials) and email-shaped
strings anywhere in the payload. Owner records must never reach a
third-party error tracker; see ``docs/threat-model.md``.
"""

from __future__ import annotations

import importlib
import re
from typing import Any, cast

from hoofline import __version__
from hoofline.errors import ConfigError

SCRUBBED = "[scrubbed]"

_sdk: Any = None

_PII_KEY = re.compile(
    r"(e-?mail|phone|password|passwd|token|secret|authorization|cookie"
    r"|dsn|address|postcode|legal_name|display_name|full_name)",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def _scrub_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: SCRUBBED
            if key in ("user", "cookies") or _PII_KEY.search(str(key))
            else _scrub_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_scrub_value(item) for item in value]
    if isinstance(value, str):
        return _EMAIL.sub(SCRUBBED, value)
    return value


def scrub_event(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """Sentry ``before_send`` hook: return a PII-scrubbed copy."""
    del hint
    return cast(dict[str, Any], _scrub_value(event))


def init_error_tracking(dsn: str | None) -> bool:
    """Initialize Sentry when ``dsn`` is set; no-op (False) unset.

    A set DSN without the ``sentry`` extra is a configuration
    error, never a silent no-op: the operator asked for reports.
    """
    global _sdk
    if dsn is None or not dsn.strip():
        return False
    try:
        sdk = importlib.import_module("sentry_sdk")
    except ImportError:
        raise ConfigError(
            "HOOFLINE_SENTRY_DSN is set but sentry-sdk is not installed",
            detail='install the extra: pip install "hoofline[sentry]"',
        ) from None
    sdk.init(
        dsn=dsn.strip(),
        release=f"hoofline@{__version__}",
        send_default_pii=False,
        traces_sample_rate=0.0,
        before_send=scrub_event,
    )
    _sdk = sdk
    return True


def capture_exception(exc: BaseException) -> bool:
    """Report ``exc`` when tracking is on; no-op (False) otherwise."""
    if _sdk is None:
        return False
    _sdk.capture_exception(exc)
    return True


def is_enabled() -> bool:
    """True once :func:`init_error_tracking` has wired the SDK."""
    return _sdk is not None
