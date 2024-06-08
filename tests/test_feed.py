"""Feed stock service: items, movements, plans, counts, metrics."""

import pytest

from hoofline import feed
from hoofline.errors import ConflictError, NotFoundError, ValidationError
from hoofline.records import Page
from hoofline.store import Store


def _item(store: Store, name: str = "Oats", reorder: int = 500) -> str:
    item = feed.add_item(
        store, actor="sam", name=name, kind="feed", unit="kg",
        reorder_level_x100=reorder,
    )
    return str(item["ref"])


def _stocked(store: Store, qty: int = 2000, cost: int = 250) -> str:
    ref = _item(store)
    feed.receive(store, actor="sam", ref=ref, qty_x100=qty, unit_cost_cents=cost)
    return ref


def test_add_item_reference_and_defaults(yard_store: Store) -> None:
    item = feed.add_item(
        yard_store, actor="sam", name=" Meadow Hay ", kind="hay",
        unit="bale", reorder_level_x100=1000,
    )
    assert str(item["ref"]).startswith("STK-")
    assert item["name"] == "Meadow Hay"
    assert item["status"] == "active"
    assert item["on_hand_x100"] == 0
    assert item["needs_reorder"] is True


def test_add_item_rejects_blank_actor_and_bad_vocab(yard_store: Store) -> None:
    with pytest.raises(ValidationError):
        feed.add_item(yard_store, actor="  ", name="Oats", kind="feed",
                      unit="kg", reorder_level_x100=0)
    with pytest.raises(ValidationError):
        feed.add_item(yard_store, actor="sam", name="Oats", kind="grain",
                      unit="kg", reorder_level_x100=0)
    with pytest.raises(ValidationError):
        feed.add_item(yard_store, actor="sam", name="Oats", kind="feed",
                      unit="kg", reorder_level_x100=-1)


def test_duplicate_name_and_kind_conflicts(yard_store: Store) -> None:
    _item(yard_store)
    with pytest.raises(ConflictError):
        _item(yard_store)
    other = feed.add_item(
        yard_store, actor="sam", name="Oats", kind="supplement",
        unit="scoop", reorder_level_x100=0,
    )
    assert other["kind"] == "supplement"


def test_weighted_average_cost_sequence(yard_store: Store) -> None:
    ref = _item(yard_store)
    first = feed.receive(yard_store, actor="sam", ref=ref,
                         qty_x100=1000, unit_cost_cents=200)
    assert first["avg_cost_cents"] == 200
    second = feed.receive(yard_store, actor="sam", ref=ref,
                          qty_x100=1000, unit_cost_cents=301)
    # (1000*200 + 1000*301) / 2000 = 250.5 -> 251 half-up.
    assert second["avg_cost_cents"] == 251
    assert second["on_hand_x100"] == 2000
    balance = feed.on_hand(yard_store, ref)
    assert balance["value_cents"] == 5020


def test_issue_beyond_on_hand_conflicts_and_rolls_back(
    yard_store: Store,
) -> None:
    ref = _stocked(yard_store, qty=300)
    with pytest.raises(ConflictError, match="negative"):
        feed.issue(yard_store, actor="sam", ref=ref, qty_x100=301)
    assert feed.on_hand(yard_store, ref)["on_hand_x100"] == 300
    history = feed.list_movements(yard_store, ref=ref, page=Page())
    assert history["total"] == 1


def test_issue_waste_adjust_values(yard_store: Store) -> None:
    ref = _stocked(yard_store, qty=1000, cost=200)
    issued = feed.issue(yard_store, actor="sam", ref=ref,
                        qty_x100=250, horse_id=7)
    assert issued["qty_x100"] == -250
    assert issued["value_cents"] == -500
    assert issued["horse_id"] == 7
    wasted = feed.waste(yard_store, actor="sam", ref=ref,
                        qty_x100=50, note="mould")
    assert wasted["on_hand_x100"] == 700
    adjusted = feed.adjust(yard_store, actor="sam", ref=ref,
                           delta_x100=-100, note="spillage")
    assert adjusted["on_hand_x100"] == 600


def test_movement_validation_is_loud(yard_store: Store) -> None:
    ref = _stocked(yard_store)
    with pytest.raises(ValidationError):
        feed.receive(yard_store, actor="sam", ref=ref,
                     qty_x100=0, unit_cost_cents=100)
    with pytest.raises(ValidationError):
        feed.receive(yard_store, actor="sam", ref=ref,
                     qty_x100=100, unit_cost_cents=-1)
    with pytest.raises(ValidationError):
        feed.adjust(yard_store, actor="sam", ref=ref,
                    delta_x100=0, note="noop")
    with pytest.raises(ValidationError):
        feed.waste(yard_store, actor="sam", ref=ref, qty_x100=10)
    with pytest.raises(NotFoundError):
        feed.issue(yard_store, actor="sam", ref="STK-NOPE99", qty_x100=10)


def test_discontinued_blocks_receipt_but_not_issue(
    yard_store: Store,
) -> None:
    ref = _stocked(yard_store, qty=500)
    stopped = feed.discontinue_item(yard_store, actor="sam", ref=ref)
    assert stopped["status"] == "discontinued"
    with pytest.raises(ConflictError, match="discontinued"):
        feed.receive(yard_store, actor="sam", ref=ref,
                     qty_x100=100, unit_cost_cents=100)
    with pytest.raises(ConflictError, match="discontinued to discontinued"):
        feed.discontinue_item(yard_store, actor="sam", ref=ref)
    issued = feed.issue(yard_store, actor="sam", ref=ref, qty_x100=500)
    assert issued["on_hand_x100"] == 0


def test_reorder_boundary_equality_counts(yard_store: Store) -> None:
    ref = _stocked(yard_store, qty=500)
    listed = feed.reorder_list(yard_store, page=Page())
    assert [i["ref"] for i in listed["items"]] == [ref]
    feed.receive(yard_store, actor="sam", ref=ref,
                 qty_x100=1, unit_cost_cents=250)
    assert feed.reorder_list(yard_store, page=Page())["total"] == 0


def test_list_items_filters_sort_and_pagination(yard_store: Store) -> None:
    _item(yard_store, "Barley")
    _item(yard_store, "Alfalfa")
    feed.add_item(yard_store, actor="sam", name="Straw", kind="bedding",
                  unit="bale", reorder_level_x100=0)
    page = feed.list_items(yard_store, page=Page(limit=2), sort="name")
    assert page["total"] == 3
    assert page["has_more"] is True
    assert [i["name"] for i in page["items"]] == ["Alfalfa", "Barley"]
    bedding = feed.list_items(yard_store, page=Page(), kind="bedding")
    assert [i["name"] for i in bedding["items"]] == ["Straw"]
    with pytest.raises(ValidationError):
        feed.list_items(yard_store, page=Page(), sort="price")
    with pytest.raises(ValidationError):
        feed.list_items(yard_store, page=Page(), kind="grain")


def test_plan_lifecycle_supersedes_previous(yard_store: Store) -> None:
    ref = _stocked(yard_store)
    first = feed.set_plan(yard_store, actor="sam", horse_id=7,
                          effective_from="2026-01-01",
                          items=[(ref, 250, 2)])
    assert first["status"] == "active"
    draft = feed.create_plan(yard_store, actor="sam", horse_id=7,
                             effective_from="2026-02-01",
                             items=[(ref, 300, 3)])
    assert draft["status"] == "draft"
    second = feed.activate_plan(yard_store, actor="sam",
                                plan_id=int(str(draft["id"])))
    assert second["status"] == "active"
    assert feed.get_plan(yard_store, int(str(first["id"])))["status"] == "superseded"
    with pytest.raises(ConflictError, match="active to active"):
        feed.activate_plan(yard_store, actor="sam",
                           plan_id=int(str(second["id"])))


def test_plan_validation(yard_store: Store) -> None:
    ref = _stocked(yard_store)
    with pytest.raises(ValidationError):
        feed.create_plan(yard_store, actor="sam", horse_id=0,
                         effective_from="2026-01-01", items=[(ref, 100, 1)])
    with pytest.raises(ValidationError):
        feed.create_plan(yard_store, actor="sam", horse_id=7,
                         effective_from="01/01/2026", items=[(ref, 100, 1)])
    with pytest.raises(ValidationError):
        feed.create_plan(yard_store, actor="sam", horse_id=7,
                         effective_from="2026-01-01", items=[])
    with pytest.raises(ValidationError, match="duplicate"):
        feed.create_plan(yard_store, actor="sam", horse_id=7,
                         effective_from="2026-01-01",
                         items=[(ref, 100, 1), (ref, 50, 1)])
    with pytest.raises(ValidationError):
        feed.create_plan(yard_store, actor="sam", horse_id=7,
                         effective_from="2026-01-01", items=[(ref, 100, 0)])
    with pytest.raises(NotFoundError):
        feed.get_plan(yard_store, 999)


def test_issue_day_idempotent_and_valued(yard_store: Store) -> None:
    ref = _stocked(yard_store, qty=2000, cost=250)
    feed.set_plan(yard_store, actor="sam", horse_id=7,
                  effective_from="2026-01-01", items=[(ref, 250, 2)])
    feed.set_plan(yard_store, actor="sam", horse_id=8,
                  effective_from="2026-06-01", items=[(ref, 100, 1)])
    day = feed.issue_day(yard_store, actor="sam", date="2026-01-02")
    assert day["issued_count"] == 1
    assert day["total_value_cents"] == 625
    again = feed.issue_day(yard_store, actor="sam", date="2026-01-02")
    assert again["issued_count"] == 0
    assert again["already_issued_count"] == 1
    assert feed.on_hand(yard_store, ref)["on_hand_x100"] == 1750


def test_issue_day_insufficient_stock_rolls_back_all(
    yard_store: Store,
) -> None:
    oats = _stocked(yard_store, qty=1000)
    hay = feed.add_item(yard_store, actor="sam", name="Hay", kind="hay",
                        unit="bale", reorder_level_x100=0)
    hay_ref = str(hay["ref"])
    feed.receive(yard_store, actor="sam", ref=hay_ref,
                 qty_x100=100, unit_cost_cents=900)
    feed.set_plan(yard_store, actor="sam", horse_id=7,
                  effective_from="2026-01-01",
                  items=[(oats, 250, 2), (hay_ref, 200, 1)])
    with pytest.raises(ConflictError, match="negative"):
        feed.issue_day(yard_store, actor="sam", date="2026-01-02")
    assert feed.on_hand(yard_store, oats)["on_hand_x100"] == 1000
    assert feed.on_hand(yard_store, hay_ref)["on_hand_x100"] == 100


def test_count_variance_creates_adjustment(yard_store: Store) -> None:
    ref = _stocked(yard_store, qty=1000)
    counted = feed.count_stock(yard_store, actor="sam", ref=ref,
                               counted_qty_x100=940, note="weekly count")
    assert counted["expected_qty_x100"] == 1000
    assert counted["variance_x100"] == -60
    assert counted["movement_id"] is not None
    assert feed.on_hand(yard_store, ref)["on_hand_x100"] == 940
    exact = feed.count_stock(yard_store, actor="sam", ref=ref,
                             counted_qty_x100=940)
    assert exact["variance_x100"] == 0
    assert exact["movement_id"] is None
    history = feed.list_counts(yard_store, ref=ref, page=Page())
    assert history["total"] == 2
    adjustments = feed.list_movements(
        yard_store, ref=ref, page=Page(), kind="adjustment")
    assert adjustments["total"] == 1


def test_metrics_and_audit_trail(yard_store: Store) -> None:
    ref = _stocked(yard_store, qty=500, cost=200)
    feed.set_plan(yard_store, actor="sam", horse_id=7,
                  effective_from="2026-01-01", items=[(ref, 100, 1)])
    metrics = feed.stock_metrics(yard_store)
    assert metrics["items_total"] == 1
    assert metrics["items_active"] == 1
    assert metrics["reorder_count"] == 1
    assert metrics["plans_active"] == 1
    assert metrics["on_hand_value_cents"] == 1000
    assert metrics["negative_on_hand_items"] == 0
    actions = [
        row["action"]
        for row in yard_store.query(
            "SELECT action FROM audit_log ORDER BY id")
    ]
    assert actions == [
        "stock.item.add", "stock.receive",
        "feed.plan.create", "feed.plan.activate",
    ]


def test_round_half_up_div_sign_symmetric() -> None:
    assert feed.round_half_up_div(150, 100) == 2
    assert feed.round_half_up_div(-150, 100) == -2
    assert feed.round_half_up_div(149, 100) == 1
    assert feed.round_half_up_div(0, 100) == 0
    with pytest.raises(ValidationError):
        feed.round_half_up_div(1, 0)


def test_list_plans_filters(yard_store: Store) -> None:
    ref = _stocked(yard_store)
    feed.set_plan(yard_store, actor="sam", horse_id=7,
                  effective_from="2026-01-01", items=[(ref, 100, 1)])
    feed.create_plan(yard_store, actor="sam", horse_id=8,
                     effective_from="2026-01-01", items=[(ref, 100, 1)])
    active = feed.list_plans(yard_store, page=Page(), status="active")
    assert active["total"] == 1
    assert active["items"][0]["horse_id"] == 7
    by_horse = feed.list_plans(yard_store, page=Page(), horse_id=8)
    assert by_horse["items"][0]["status"] == "draft"
