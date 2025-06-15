"""Permission catalog and seed matrix rules."""

from __future__ import annotations

import pytest

from hoofline.access_common import PERMISSIONS, SEED_MATRIX, permission_code, role
from hoofline.errors import ValidationError


def test_seed_matrix_design_rules() -> None:
    assert "user.manage" not in SEED_MATRIX["manager"]
    assert set(SEED_MATRIX["manager"]) == set(PERMISSIONS) - {"user.manage"}
    assert "invoice.issue" not in SEED_MATRIX["staff"]
    assert "invoice.void" not in SEED_MATRIX["staff"]
    assert all(code.endswith(".read") for code in SEED_MATRIX["viewer"])
    assert "lesson.manage" in SEED_MATRIX["instructor"]
    assert "health.manage" not in SEED_MATRIX["instructor"]
    assert "health.read" in SEED_MATRIX["instructor"]


def test_permission_code_validation() -> None:
    assert permission_code("invoice.issue") == "invoice.issue"
    for bad in ("invoice", "Invoice.issue", "invoice.fly", "a.b.c", ""):
        with pytest.raises(ValidationError):
            permission_code(bad)
    with pytest.raises(ValidationError):
        role("superuser")
