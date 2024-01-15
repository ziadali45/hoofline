"""Base record helpers: UTC ISO timestamps, actor attribution, references,
and bounded pagination that rejects out-of-range requests, never clamps.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

from hoofline.errors import ValidationError
from hoofline.validation import require_actor, require_int

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 500


def utc_now_iso() -> str:
    """Current UTC time as ISO text with a ``Z`` suffix."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def new_reference(prefix: str) -> str:
    """Human-facing reference like ``HRS-9F3K2Q``; prefix is validated."""
    cleaned = prefix.strip().upper()
    if not cleaned.isalpha() or not 2 <= len(cleaned) <= 5:
        raise ValidationError("reference prefix must be 2-5 letters", detail=prefix)
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    suffix = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"{cleaned}-{suffix}"


@dataclass(frozen=True)
class RecordMeta:
    """Attribution and timestamps every mutable record carries."""

    created_at: str
    created_by: str
    updated_at: str
    updated_by: str

    @classmethod
    def created(cls, actor: str, *, at: str | None = None) -> RecordMeta:
        stamp = at or utc_now_iso()
        who = require_actor(actor)
        return cls(created_at=stamp, created_by=who, updated_at=stamp, updated_by=who)

    def touched(self, actor: str, *, at: str | None = None) -> RecordMeta:
        return RecordMeta(
            created_at=self.created_at,
            created_by=self.created_by,
            updated_at=at or utc_now_iso(),
            updated_by=require_actor(actor),
        )


@dataclass(frozen=True)
class Page:
    """A validated page request; ``limit``/``offset`` feed bound SQL."""

    limit: int = DEFAULT_PAGE_SIZE
    offset: int = 0

    def __post_init__(self) -> None:
        require_int(self.limit, "limit", minimum=1, maximum=MAX_PAGE_SIZE)
        require_int(self.offset, "offset", minimum=0)


def require_sort(value: str, allowed: tuple[str, ...]) -> tuple[str, bool]:
    """Validate ``field`` or ``-field`` against an allow-list.

    Returns ``(field, descending)``. The field never reaches SQL as
    raw text: callers map it through their own column allow-list.
    """
    cleaned = value.strip()
    descending = cleaned.startswith("-")
    field = cleaned[1:] if descending else cleaned
    if field not in allowed:
        raise ValidationError(
            f"sort must be one of {', '.join(allowed)}",
            detail=value,
        )
    return field, descending


def page_of(rows: list[dict[str, object]], total: int, page: Page) -> dict[str, object]:
    """Wrap one page of row dicts with its total for JSON output."""
    require_int(total, "total", minimum=0)
    return {
        "items": rows,
        "total": total,
        "limit": page.limit,
        "offset": page.offset,
        "has_more": page.offset + len(rows) < total,
    }
