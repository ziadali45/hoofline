"""Typed errors with stable codes and process exit codes.

Every failure Hoofline raises on purpose is a :class:`HooflineError`.
Each subclass pins a stable machine-readable ``code`` (never renamed
once shipped) and the process ``exit_code`` the CLI returns for it:

=====  =====================
exit   meaning
=====  =====================
0      success (no error)
1      unexpected internal
2      usage / validation
3      not found
4      conflict
5      permission denied
6      storage / database
7      configuration
=====  =====================
"""

from __future__ import annotations


class HooflineError(Exception):
    """Base class for all deliberate Hoofline failures."""

    code = "internal_error"
    exit_code = 1

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        if not message.strip():
            raise ValueError("error message must not be blank")
        super().__init__(message)
        self.message = message
        self.detail = detail

    def to_dict(self) -> dict[str, object]:
        """Render as a JSON-ready mapping for ``--json`` output."""
        payload: dict[str, object] = {
            "error": self.code,
            "message": self.message,
            "exit_code": self.exit_code,
        }
        if self.detail is not None:
            payload["detail"] = self.detail
        return payload


class ValidationError(HooflineError):
    """Input failed validation; the caller can fix and retry."""

    code = "validation_error"
    exit_code = 2


class NotFoundError(HooflineError):
    """The named record does not exist."""

    code = "not_found"
    exit_code = 3


class ConflictError(HooflineError):
    """The request conflicts with current state (duplicate, overlap)."""

    code = "conflict"
    exit_code = 4


class PermissionDeniedError(HooflineError):
    """The actor lacks the permission the operation requires."""

    code = "permission_denied"
    exit_code = 5


class StorageError(HooflineError):
    """The database could not be opened, written, or migrated."""

    code = "storage_error"
    exit_code = 6


class ConfigError(HooflineError):
    """Configuration is missing or invalid."""

    code = "config_error"
    exit_code = 7
