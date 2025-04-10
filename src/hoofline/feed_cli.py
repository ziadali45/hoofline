"""CLI for feed/hay/bedding stock (``stock``) and feed plans (``feed``).

Global flags precede the subcommand, matching the foundation CLI:
``hoofline --db yard.db --json stock item list``. Text output mirrors
the JSON fields exactly (same keys, same values); quantities stay in
x100 integers and money in USD cents in both renderings, so nothing
is rounded differently for humans. Mutations require ``--actor``.
"""

from __future__ import annotations

import argparse

from hoofline import feed
from hoofline.config import from_env
from hoofline.errors import ValidationError
from hoofline.observability import configure_runtime
from hoofline.records import Page
from hoofline.schema import apply_migrations
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _page_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _render(payload: dict[str, object], indent: int = 0) -> str:
    lines: list[str] = []
    pad = "  " * indent
    for key, value in payload.items():
        if isinstance(value, dict):
            lines.append(f"{pad}{key}:")
            lines.append(_render(value, indent + 1))
        elif isinstance(value, list):
            lines.append(f"{pad}{key}:")
            for entry in value:
                if isinstance(entry, dict):
                    lines.append(_render(entry, indent + 1))
                else:
                    lines.append(f"{pad}  {entry}")
        else:
            lines.append(f"{pad}{key}: {value}")
    return "\n".join(lines)


def _result(payload: dict[str, object]) -> Result:
    return payload, _render(payload), 0


def _page_from_args(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def _add_stock_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    stock = sub.add_parser("stock", help="feed, hay, and bedding stock")
    commands = stock.add_subparsers(dest="stock_command", required=True)
    item = commands.add_parser("item", help="stock items")
    item_commands = item.add_subparsers(dest="item_command", required=True)
    add = item_commands.add_parser("add", help="add a stock item")
    _actor(add)
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True, choices=feed.ITEM_KINDS)
    add.add_argument("--unit", required=True, choices=feed.ITEM_UNITS)
    add.add_argument("--reorder-level-x100", type=int, required=True)
    listing = item_commands.add_parser("list", help="list stock items")
    listing.add_argument("--kind", choices=feed.ITEM_KINDS)
    listing.add_argument("--status", choices=feed.ITEM_STATUSES)
    _page_args(listing, "name")
    show = item_commands.add_parser("show", help="show one stock item")
    show.add_argument("ref")
    stop = item_commands.add_parser("discontinue", help="discontinue an item")
    _actor(stop)
    stop.add_argument("ref")
    receive = commands.add_parser("receive", help="receive stock in")
    _actor(receive)
    receive.add_argument("ref")
    receive.add_argument("--qty-x100", type=int, required=True)
    receive.add_argument("--unit-cost-cents", type=int, required=True)
    receive.add_argument("--at")
    receive.add_argument("--note")
    for name, help_text in (
        ("issue", "issue stock out"),
        ("waste", "record waste/spoilage out"),
    ):
        move = commands.add_parser(name, help=help_text)
        _actor(move)
        move.add_argument("ref")
        move.add_argument("--qty-x100", type=int, required=True)
        move.add_argument("--at")
        move.add_argument("--note", required=(name == "waste"))
        if name == "issue":
            move.add_argument("--horse-id", type=int)
    _add_stock_queries(commands)


def _add_stock_queries(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    adjust = commands.add_parser("adjust", help="signed stock correction")
    _actor(adjust)
    adjust.add_argument("ref")
    adjust.add_argument("--delta-x100", type=int, required=True)
    adjust.add_argument("--note", required=True)
    adjust.add_argument("--at")
    on_hand = commands.add_parser("on-hand", help="balance for one item")
    on_hand.add_argument("ref")
    reorder = commands.add_parser("reorder", help="items at/below reorder level")
    _page_args(reorder, "name")
    movements = commands.add_parser("movements", help="movement history")
    movements.add_argument("ref")
    movements.add_argument("--kind", choices=feed.MOVEMENT_KINDS)
    _page_args(movements, "-id")
    count = commands.add_parser("count", help="record a physical count")
    _actor(count)
    count.add_argument("ref")
    count.add_argument("--counted-qty-x100", type=int, required=True)
    count.add_argument("--at")
    count.add_argument("--note")
    counts = commands.add_parser("counts", help="count history for an item")
    counts.add_argument("ref")
    _page_args(counts, "-id")
    commands.add_parser("metrics", help="aggregate stock metrics")


def _plan_item_args(parser: argparse.ArgumentParser) -> None:
    _actor(parser)
    parser.add_argument("--horse-id", type=int, required=True)
    parser.add_argument("--effective-from", required=True, help="YYYY-MM-DD")
    parser.add_argument(
        "--item",
        action="append",
        required=True,
        metavar="REF:QTY_X100:MEALS",
        help="repeatable, e.g. STK-ABC123:250:2",
    )


def _add_feed_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    feed_parser = sub.add_parser("feed", help="per-horse feed plans")
    commands = feed_parser.add_subparsers(dest="feed_command", required=True)
    plan = commands.add_parser("plan", help="feed plans")
    plan_commands = plan.add_subparsers(dest="plan_command", required=True)
    _plan_item_args(plan_commands.add_parser("create", help="create a draft plan"))
    _plan_item_args(plan_commands.add_parser("set", help="create and activate"))
    activate = plan_commands.add_parser("activate", help="activate a draft plan")
    _actor(activate)
    activate.add_argument("plan_id", type=int)
    show = plan_commands.add_parser("show", help="show one plan")
    show.add_argument("plan_id", type=int)
    listing = plan_commands.add_parser("list", help="list plans")
    listing.add_argument("--horse-id", type=int)
    listing.add_argument("--status", choices=feed.PLAN_STATUSES)
    _page_args(listing, "horse_id")
    issue_day = commands.add_parser("issue-day", help="issue one day of feed from active plans")
    _actor(issue_day)
    issue_day.add_argument("--date", required=True, help="YYYY-MM-DD")


def add_feed_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``stock`` and ``feed`` on the foundation parser."""
    _add_stock_parser(sub)
    _add_feed_parser(sub)


def _open_store(args: argparse.Namespace) -> Store:
    config = from_env(db_override=args.db)
    configure_runtime(
        log_level=config.log_level, sentry_dsn=config.sentry_dsn, command=args.command
    )
    store = Store(config.db_path, busy_timeout_ms=config.busy_timeout_ms).open()
    apply_migrations(store)
    return store


def _parse_plan_items(specs: list[str]) -> list[feed.PlanItemInput]:
    items: list[feed.PlanItemInput] = []
    for spec in specs:
        parts = spec.split(":")
        if len(parts) != 3:
            raise ValidationError("plan item must be REF:QTY_X100:MEALS", detail=spec)
        try:
            qty, meals = int(parts[1]), int(parts[2])
        except ValueError:
            raise ValidationError("plan item qty and meals must be integers", detail=spec) from None
        items.append((parts[0], qty, meals))
    return items


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def _handle_item(store: Store, args: argparse.Namespace) -> Result:
    if args.item_command == "add":
        return _result(
            feed.add_item(
                store,
                actor=args.actor,
                name=args.name,
                kind=args.kind,
                unit=args.unit,
                reorder_level_x100=args.reorder_level_x100,
            )
        )
    if args.item_command == "list":
        return _result(
            feed.list_items(
                store,
                page=_page(args),
                sort=args.sort,
                kind=args.kind,
                status=args.status,
            )
        )
    if args.item_command == "show":
        return _result(feed.get_item(store, args.ref))
    if args.item_command == "discontinue":
        return _result(feed.discontinue_item(store, actor=args.actor, ref=args.ref))
    raise ValidationError(f"unknown item command: {args.item_command}")


def _handle_stock(store: Store, args: argparse.Namespace) -> Result:
    command = args.stock_command
    if command == "item":
        return _handle_item(store, args)
    if command == "receive":
        return _result(
            feed.receive(
                store,
                actor=args.actor,
                ref=args.ref,
                qty_x100=args.qty_x100,
                unit_cost_cents=args.unit_cost_cents,
                at=args.at,
                note=args.note,
            )
        )
    if command == "issue":
        return _result(
            feed.issue(
                store,
                actor=args.actor,
                ref=args.ref,
                qty_x100=args.qty_x100,
                at=args.at,
                note=args.note,
                horse_id=args.horse_id,
            )
        )
    if command == "waste":
        return _result(
            feed.waste(
                store,
                actor=args.actor,
                ref=args.ref,
                qty_x100=args.qty_x100,
                at=args.at,
                note=args.note,
            )
        )
    if command == "adjust":
        return _result(
            feed.adjust(
                store,
                actor=args.actor,
                ref=args.ref,
                delta_x100=args.delta_x100,
                note=args.note,
                at=args.at,
            )
        )
    if command == "on-hand":
        return _result(feed.on_hand(store, args.ref))
    if command == "reorder":
        return _result(feed.reorder_list(store, page=_page(args), sort=args.sort))
    if command == "movements":
        return _result(
            feed.list_movements(
                store,
                ref=args.ref,
                page=_page(args),
                sort=args.sort,
                kind=args.kind,
            )
        )
    if command == "count":
        return _result(
            feed.count_stock(
                store,
                actor=args.actor,
                ref=args.ref,
                counted_qty_x100=args.counted_qty_x100,
                at=args.at,
                note=args.note,
            )
        )
    if command == "counts":
        return _result(feed.list_counts(store, ref=args.ref, page=_page(args), sort=args.sort))
    if command == "metrics":
        return _result(feed.stock_metrics(store))
    raise ValidationError(f"unknown stock command: {command}")


def _handle_feed(store: Store, args: argparse.Namespace) -> Result:
    if args.feed_command == "issue-day":
        return _result(feed.issue_day(store, actor=args.actor, date=args.date))
    if args.feed_command != "plan":
        raise ValidationError(f"unknown feed command: {args.feed_command}")
    if args.plan_command in ("create", "set"):
        create = feed.create_plan if args.plan_command == "create" else feed.set_plan
        return _result(
            create(
                store,
                actor=args.actor,
                horse_id=args.horse_id,
                effective_from=args.effective_from,
                items=_parse_plan_items(args.item),
            )
        )
    if args.plan_command == "activate":
        return _result(feed.activate_plan(store, actor=args.actor, plan_id=args.plan_id))
    if args.plan_command == "show":
        return _result(feed.get_plan(store, args.plan_id))
    if args.plan_command == "list":
        return _result(
            feed.list_plans(
                store,
                page=_page(args),
                sort=args.sort,
                horse_id=args.horse_id,
                status=args.status,
            )
        )
    raise ValidationError(f"unknown plan command: {args.plan_command}")


def handle_feed_command(args: argparse.Namespace) -> Result:
    """Dispatch a ``stock``/``feed`` invocation; opens and closes the store."""
    store = _open_store(args)
    try:
        if args.command == "stock":
            return _handle_stock(store, args)
        return _handle_feed(store, args)
    finally:
        store.close()
