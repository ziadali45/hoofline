"""Validators accept exact values and reject everything else loudly."""

import pytest

from hoofline.errors import ValidationError
from hoofline.validation import (
    optional_text,
    parse_iso_date,
    parse_iso_datetime,
    require_actor,
    require_choice,
    require_country,
    require_email,
    require_int,
    require_money_cents,
    require_phone,
    require_text,
)


def test_require_text_strips_and_bounds() -> None:
    assert require_text("  Willow  ", "name") == "Willow"
    with pytest.raises(ValidationError):
        require_text("   ", "name")
    with pytest.raises(ValidationError):
        require_text("x" * 11, "name", max_length=10)


def test_optional_text_none_vs_blank() -> None:
    assert optional_text(None, "note") is None
    assert optional_text(" hi ", "note") == "hi"
    with pytest.raises(ValidationError):
        optional_text("  ", "note")


def test_require_int_rejects_bool_float_and_bounds() -> None:
    assert require_int(5, "n", minimum=1, maximum=10) == 5
    for bad in (True, 1.5, "5"):
        with pytest.raises(ValidationError):
            require_int(bad, "n")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        require_int(0, "n", minimum=1)
    with pytest.raises(ValidationError):
        require_int(11, "n", maximum=10)


def test_actor_money_and_choice() -> None:
    assert require_actor(" sam ") == "sam"
    with pytest.raises(ValidationError):
        require_actor("")
    assert require_money_cents(0, "price") == 0
    assert require_money_cents(-50, "adjustment", allow_negative=True) == -50
    with pytest.raises(ValidationError):
        require_money_cents(-1, "price")
    assert require_choice("full", "livery", ("full", "grass")) == "full"
    with pytest.raises(ValidationError):
        require_choice("diy", "livery", ("full", "grass"))


def test_iso_date_strict() -> None:
    assert parse_iso_date("2026-02-28", "due") == "2026-02-28"
    for bad in ("2026-2-8", "28/02/2026", "2026-02-30", ""):
        with pytest.raises(ValidationError):
            parse_iso_date(bad, "due")


def test_iso_datetime_requires_timezone_and_normalizes_utc() -> None:
    assert parse_iso_datetime("2026-01-01T12:00:00+02:00", "at") == "2026-01-01T10:00:00Z"
    assert parse_iso_datetime("2026-01-01T10:00:00Z", "at") == "2026-01-01T10:00:00Z"
    for bad in ("2026-01-01T10:00:00", "tomorrow", ""):
        with pytest.raises(ValidationError):
            parse_iso_datetime(bad, "at")


def test_email_phone_country_shapes() -> None:
    assert require_email("  Sam@Example.COM ") == "sam@example.com"
    for bad in ("sam@example", "a@@b.co", "@b.co", "a@b..co", "a b@c.co"):
        with pytest.raises(ValidationError):
            require_email(bad)
    assert require_phone("+442071234567") == "+442071234567"
    assert require_phone("+1234567") == "+1234567"
    for bad in ("442071234567", "+123456", "+1234567890123456", "+01234567"):
        with pytest.raises(ValidationError):
            require_phone(bad)
    assert require_country("gb") == "GB"
    for bad in ("GBR", "G1", ""):
        with pytest.raises(ValidationError):
            require_country(bad)
