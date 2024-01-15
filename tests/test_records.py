"""Record helpers: references, metadata, pagination, sorting."""

import re

import pytest

from hoofline.errors import ValidationError
from hoofline.records import Page, RecordMeta, new_reference, page_of, require_sort, utc_now_iso


def test_utc_now_iso_shape() -> None:
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", utc_now_iso())


def test_new_reference_shape_and_prefix_validation() -> None:
    assert re.fullmatch(r"HRS-[A-Z2-9]{6}", new_reference("hrs"))
    for bad in ("H", "TOOLONG", "H1", ""):
        with pytest.raises(ValidationError):
            new_reference(bad)


def test_record_meta_created_and_touched() -> None:
    meta = RecordMeta.created("sam", at="2026-01-01T00:00:00Z")
    assert meta.created_by == meta.updated_by == "sam"
    later = meta.touched("jo", at="2026-01-02T00:00:00Z")
    assert later.created_at == meta.created_at
    assert later.updated_by == "jo"
    with pytest.raises(ValidationError):
        RecordMeta.created("  ")


def test_page_bounds_reject_not_clamp() -> None:
    assert Page().limit == 50
    for kwargs in ({"limit": 0}, {"limit": 501}, {"offset": -1}):
        with pytest.raises(ValidationError):
            Page(**kwargs)


def test_require_sort_allow_list() -> None:
    assert require_sort("name", ("name", "id")) == ("name", False)
    assert require_sort("-name", ("name", "id")) == ("name", True)
    with pytest.raises(ValidationError):
        require_sort("name; DROP TABLE horses", ("name", "id"))


def test_page_of_wraps_total_and_has_more() -> None:
    payload = page_of([{"id": 1}], total=3, page=Page(limit=1, offset=0))
    assert payload["has_more"] is True
    assert payload["total"] == 3
