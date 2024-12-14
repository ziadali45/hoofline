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

import re
from typing import Any, cast

SCRUBBED = "[scrubbed]"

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


def scrub_event(
    event: dict[str, Any], hint: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Sentry ``before_send`` hook: return a PII-scrubbed copy."""
    del hint
    return cast(dict[str, Any], _scrub_value(event))
