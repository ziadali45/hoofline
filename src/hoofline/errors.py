"""Typed errors with stable codes and process exit codes.

Every deliberate failure is a :class:`HooflineError`; each subclass
pins a stable ``code`` (never renamed once shipped) and the process
``exit_code`` the CLI returns. The exit-code table lives in README.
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
    code, exit_code = "validation_error", 2


class NotFoundError(HooflineError):
    code, exit_code = "not_found", 3


class ConflictError(HooflineError):
    code, exit_code = "conflict", 4


class PermissionDeniedError(HooflineError):
    code, exit_code = "permission_denied", 5


class StorageError(HooflineError):
    code, exit_code = "storage_error", 6


class ConfigError(HooflineError):
    code, exit_code = "config_error", 7
