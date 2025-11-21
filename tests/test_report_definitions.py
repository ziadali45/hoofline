"""Saved report definitions: upsert, params, archive lifecycle."""

import pytest

from hoofline import report_definitions as definitions
from hoofline.errors import ConflictError
from hoofline.records import Page
from hoofline.store import Store


def _set(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {"actor": "jo", "code": "MONTHLY_OCC", "name": "Monthly occupancy",
                               "kind": "occupancy", "params": {"group_by": "barn"}}
    args.update(over)
    return definitions.set_definition(store, **args)  # type: ignore[arg-type]


def test_set_get_update_and_list(yard_store: Store) -> None:
    created = _set(yard_store)
    assert str(created["ref"]).startswith("RPT-")
    assert created["code"] == "MONTHLY_OCC" and created["status"] == "active"
    assert created["params"] == {"group_by": "barn"}
    updated = _set(yard_store, name="Occupancy by barn", params={"limit_rows": 10})
    assert updated["ref"] == created["ref"] and updated["params"] == {"limit_rows": 10}
    _set(yard_store, code="ARREARS", name="Arrears", kind="ageing", params=None)
    page = definitions.list_definitions(yard_store, page=Page(limit=10), kind="ageing")
    assert page["total"] == 1
    items = page["items"]
    assert isinstance(items, list) and items[0]["code"] == "ARREARS"
    assert definitions.get_definition(yard_store, "monthly_occ")["name"] == "Occupancy by barn"


def test_archive_blocks_edits_until_reactivated(yard_store: Store) -> None:
    _set(yard_store)
    archived = definitions.set_definition_status(
        yard_store, actor="jo", code="MONTHLY_OCC", status="archived")
    assert archived["status"] == "archived"
    with pytest.raises(ConflictError, match="archived"):
        _set(yard_store)
    with pytest.raises(ConflictError, match="cannot move"):
        definitions.set_definition_status(
            yard_store, actor="jo", code="MONTHLY_OCC", status="archived")
    back = definitions.set_definition_status(
        yard_store, actor="jo", code="MONTHLY_OCC", status="active")
    assert back["status"] == "active"

