"""Shared input validation: helpers raise ValidationError naming the field.

They never clamp, truncate, or substitute defaults: a value is either
exactly acceptable or the operation stops.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

from hoofline.errors import ValidationError

MAX_TEXT = 500
MAX_NAME = 120


def require_text(value: str, field: str, *, max_length: int = MAX_TEXT) -> str:
    """Return ``value`` stripped, rejecting blanks and overlong text."""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text", detail=type(value).__name__)
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"{field} must not be blank")
    if len(cleaned) > max_length:
        raise ValidationError(
            f"{field} is too long",
            detail=f"{len(cleaned)} chars, max {max_length}",
        )
    return cleaned


def optional_text(value: str | None, field: str, *, max_length: int = MAX_TEXT) -> str | None:
    """Like :func:`require_text` but ``None`` stays ``None``.

    A present-but-blank string is still an error: callers must pass
    ``None`` explicitly when they mean "no value".
    """
    if value is None:
        return None
    return require_text(value, field, max_length=max_length)


def require_int(
    value: int,
    field: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    """Return ``value`` if it is a true int within the given bounds."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer", detail=repr(value))
    if minimum is not None and value < minimum:
        raise ValidationError(f"{field} is below minimum", detail=f"{value} < {minimum}")
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field} is above maximum", detail=f"{value} > {maximum}")
    return value


def require_actor(value: str) -> str:
    """Every mutation names its actor; blank actors are rejected."""
    return require_text(value, "actor", max_length=MAX_NAME)


_CODE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,40}$")


def require_code(value: str) -> str:
    """Normalize a domain code: upper case, letters/digits/dashes/underscores."""
    cleaned = require_text(value, "code", max_length=41).upper()
    if not _CODE.match(cleaned):
        raise ValidationError("code must be letters, digits, dashes, underscores",
                              detail=cleaned)
    return cleaned


def require_bool(value: bool, field: str) -> bool:
    """Return ``value`` if it is a true bool; 0/1 and text are rejected."""
    if not isinstance(value, bool):
        raise ValidationError(f"{field} must be a boolean", detail=repr(value))
    return value


def require_money_cents(value: int, field: str, *, allow_negative: bool = False) -> int:
    """Money is integer USD cents; floats and bools are rejected."""
    cents = require_int(value, field)
    if not allow_negative and cents < 0:
        raise ValidationError(f"{field} must not be negative", detail=str(cents))
    return cents


def require_choice(value: str, field: str, choices: tuple[str, ...]) -> str:
    """Return ``value`` if it is exactly one of ``choices``."""
    cleaned = require_text(value, field, max_length=MAX_NAME)
    if cleaned not in choices:
        raise ValidationError(
            f"{field} must be one of {', '.join(choices)}",
            detail=cleaned,
        )
    return cleaned


def _parse_iso(value: str, field: str, kind: str, max_length: int) -> tuple[str, date | datetime]:
    cleaned = require_text(value, field, max_length=max_length)
    parser = date.fromisoformat if kind == "date" else datetime.fromisoformat
    try:
        return cleaned, parser(cleaned.replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError(f"{field} must be an ISO {kind}", detail=cleaned) from None


def parse_iso_date(value: str, field: str) -> str:
    """Validate an ISO ``YYYY-MM-DD`` date, returning it normalized."""
    cleaned, parsed = _parse_iso(value, field, "date", 10)
    if parsed.isoformat() != cleaned:
        raise ValidationError(f"{field} must be YYYY-MM-DD", detail=cleaned)
    return cleaned


def parse_iso_datetime(value: str, field: str) -> str:
    """Validate an ISO datetime with timezone, normalized to UTC text."""
    cleaned, parsed = _parse_iso(value, field, "datetime", 40)
    if not isinstance(parsed, datetime) or parsed.tzinfo is None:
        raise ValidationError(f"{field} must carry a timezone", detail=cleaned)
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def require_email(value: str, field: str = "email") -> str:
    """Normalize an email to lower case, rejecting malformed shapes.

    Exactly one ``@``, non-empty local part, and a dotted domain with
    no empty labels or spaces. Nothing is repaired silently beyond
    the documented lower-casing and outer strip.
    """
    cleaned = require_text(value, field, max_length=254).lower()
    if cleaned.count("@") != 1 or any(ch.isspace() for ch in cleaned):
        raise ValidationError(f"{field} must be a valid email", detail=cleaned)
    local, domain = cleaned.split("@")
    labels = domain.split(".")
    if not local or len(labels) < 2 or any(not label for label in labels):
        raise ValidationError(f"{field} must be a valid email", detail=cleaned)
    if local.startswith(".") or local.endswith(".") or ".." in cleaned:
        raise ValidationError(f"{field} must be a valid email", detail=cleaned)
    return cleaned


def require_phone(value: str, field: str = "phone") -> str:
    """Validate an E.164-ish phone: ``+`` then 7-15 digits, first non-zero."""
    cleaned = require_text(value, field, max_length=16)
    digits = cleaned[1:] if cleaned.startswith("+") else ""
    if not digits.isdigit() or not 7 <= len(digits) <= 15 or digits.startswith("0"):
        raise ValidationError(f"{field} must be + followed by 7-15 digits", detail=cleaned)
    return cleaned


def require_country(value: str, field: str = "country") -> str:
    """Validate an ISO-3166 alpha-2 country code, normalized upper case."""
    cleaned = require_text(value, field, max_length=2).upper()
    if len(cleaned) != 2 or not cleaned.isalpha():
        raise ValidationError(f"{field} must be an ISO-2 code", detail=cleaned)
    return cleaned


def round_half_up_div(numerator: int, denominator: int) -> int:
    """Integer ``round(numerator / denominator)``, halves up.

    Sign-symmetric so a credit of the same magnitude rounds the
    same way as the charge it reverses. Exact integers only; this
    is the one rounding rule for money and quantities alike.
    """
    require_int(numerator, "numerator")
    require_int(denominator, "denominator", minimum=1)
    if numerator >= 0:
        return (2 * numerator + denominator) // (2 * denominator)
    return -round_half_up_div(-numerator, denominator)



def hourly_pay_cents(minutes: int, hourly_cents: int) -> int:
    """Pay for ``minutes`` at an hourly USD-cent rate, half-up per entry."""
    require_int(minutes, "minutes", minimum=0)
    require_money_cents(hourly_cents, "hourly_cents")
    return round_half_up_div(minutes * hourly_cents, 60)
