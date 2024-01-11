"""Errors carry stable codes and the documented exit codes."""

import pytest

from hoofline.errors import (
    ConfigError,
    ConflictError,
    HooflineError,
    NotFoundError,
    PermissionDeniedError,
    StorageError,
    ValidationError,
)

CASES = [
    (HooflineError, "internal_error", 1),
    (ValidationError, "validation_error", 2),
    (NotFoundError, "not_found", 3),
    (ConflictError, "conflict", 4),
    (PermissionDeniedError, "permission_denied", 5),
    (StorageError, "storage_error", 6),
    (ConfigError, "config_error", 7),
]


@pytest.mark.parametrize(("cls", "code", "exit_code"), CASES)
def test_error_code_and_exit(cls: type[HooflineError], code: str, exit_code: int) -> None:
    err = cls("something failed")
    assert err.code == code
    assert err.exit_code == exit_code
    assert err.to_dict() == {"error": code, "message": "something failed", "exit_code": exit_code}


def test_detail_is_included_when_present() -> None:
    err = ValidationError("bad horse", detail="name is blank")
    assert err.to_dict()["detail"] == "name is blank"


@pytest.mark.parametrize("message", ["", "   ", "\n\t"])
def test_blank_message_rejected(message: str) -> None:
    with pytest.raises(ValueError, match="must not be blank"):
        ValidationError(message)
