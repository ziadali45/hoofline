"""Shared input validation: helpers raise ValidationError naming the field.

They never clamp, truncate, or substitute defaults: a value is either
exactly acceptable or the operation stops.
"""

from __future__ import annotations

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
