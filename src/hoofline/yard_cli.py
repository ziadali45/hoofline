"""Argparse wiring and text rendering for yard commands.

Commands: ``box``, ``paddock``, ``turnout`` (with nested ``group``),
and ``yard`` reports. Global ``--db``/``--json`` come before the
command, as with the foundation commands. Every mutation requires
``--actor``; every list takes ``--limit/--offset/--sort``.
"""

from __future__ import annotations

import argparse

from hoofline.boxes import BOX_KINDS, BOX_STATUSES
from hoofline.errors import HooflineError
from hoofline.paddocks import PADDOCK_STATUSES, PADDOCK_SURFACES
from hoofline.records import DEFAULT_PAGE_SIZE
from hoofline.store import Store
from hoofline.turnout import GROUP_STATUSES
from hoofline.turnout_sessions import SESSION_STATUSES
from hoofline.yard_handlers import (
    BOX_HANDLERS,
    GROUP_HANDLERS,
    PADDOCK_HANDLERS,
    SESSION_HANDLERS,
    YARD_HANDLERS,
    Handler,
)

YARD_COMMANDS = ("box", "paddock", "turnout", "yard")


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is making this change")


def _list_args(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=DEFAULT_PAGE_SIZE)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _box_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    box = sub.add_parser("box", help="stables and box assignments")
    actions = box.add_subparsers(dest="box_command", required=True)
    add = actions.add_parser("add", help="create a box")
    _actor(add)
    add.add_argument("--barn", required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--size-m2-x10", type=int, required=True,
                     help="floor area in m2 x10 (144 = 14.4 m2)")
    add.add_argument("--kind", choices=BOX_KINDS, required=True)
    listing = actions.add_parser("list", help="list boxes with occupancy")
    _list_args(listing, "barn")
    listing.add_argument("--status", choices=BOX_STATUSES)
    listing.add_argument("--barn")
    listing.add_argument("--kind", choices=BOX_KINDS)
    listing.add_argument("--on-date", help="occupancy date YYYY-MM-DD")
    show = actions.add_parser("show", help="show one box")
    show.add_argument("--id", type=int, required=True)
    assign = actions.add_parser("assign", help="assign a horse to a box")
    _actor(assign)
    assign.add_argument("--box-id", type=int, required=True)
    assign.add_argument("--horse-id", type=int, required=True)
    assign.add_argument("--from-date", required=True)
    assign.add_argument("--to-date")
    assign.add_argument("--horse-isolation", action="store_true",
                        help="assert the horse has the isolation flag")
    unassign = actions.add_parser("unassign", help="end an assignment")
    _actor(unassign)
    unassign.add_argument("--assignment-id", type=int, required=True)
    unassign.add_argument("--to-date", required=True)
    assignments = actions.add_parser("assignments", help="list assignments")
    _list_args(assignments, "from_date")
    assignments.add_argument("--box-id", type=int)
    assignments.add_argument("--horse-id", type=int)
    assignments.add_argument("--status", choices=("active", "ended"))
    for name in ("maintenance", "reopen", "retire"):
        action = actions.add_parser(name, help=f"move a box: {name}")
        _actor(action)
        action.add_argument("--id", type=int, required=True)
        action.add_argument("--on-date")


def _paddock_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    paddock = sub.add_parser("paddock", help="turnout paddocks")
    actions = paddock.add_subparsers(dest="paddock_command", required=True)
    add = actions.add_parser("add", help="create a paddock")
    _actor(add)
    add.add_argument("--name", required=True)
    add.add_argument("--area-m2", type=int, required=True)
    add.add_argument("--capacity-horses", type=int, required=True)
    add.add_argument("--surface", choices=PADDOCK_SURFACES, required=True)
    listing = actions.add_parser("list", help="list paddocks")
    _list_args(listing, "name")
    listing.add_argument("--status", choices=PADDOCK_STATUSES)
    listing.add_argument("--surface", choices=PADDOCK_SURFACES)
    show = actions.add_parser("show", help="show one paddock")
    show.add_argument("--id", type=int, required=True)
    for name in ("rest", "reopen", "retire"):
        action = actions.add_parser(name, help=f"move a paddock: {name}")
        _actor(action)
        action.add_argument("--id", type=int, required=True)


def _yard_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    yard = sub.add_parser("yard", help="yard occupancy, metrics, health")
    actions = yard.add_subparsers(dest="yard_command", required=True)
    occupancy = actions.add_parser("occupancy", help="occupancy snapshot")
    occupancy.add_argument("--on-date")
    actions.add_parser("metrics", help="yard counters")
    health = actions.add_parser("health", help="yard invariant health")
    health.add_argument("--on-date")


def _group_parser(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    group = actions.add_parser("group", help="turnout groups")
    group_actions = group.add_subparsers(dest="group_command", required=True)
    create = group_actions.add_parser("create", help="create a group on a paddock")
    _actor(create)
    create.add_argument("--name", required=True)
    create.add_argument("--paddock-id", type=int, required=True)
    listing = group_actions.add_parser("list", help="list groups")
    _list_args(listing, "name")
    listing.add_argument("--paddock-id", type=int)
    listing.add_argument("--status", choices=GROUP_STATUSES)
    show = group_actions.add_parser("show", help="show one group")
    show.add_argument("--id", type=int, required=True)
    for name in ("add-horse", "remove-horse"):
        action = group_actions.add_parser(name, help=f"{name} in a group")
        _actor(action)
        action.add_argument("--group-id", type=int, required=True)
        action.add_argument("--horse-id", type=int, required=True)
    archive = group_actions.add_parser("archive", help="archive a group")
    _actor(archive)
    archive.add_argument("--id", type=int, required=True)


def _turnout_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    turnout = sub.add_parser("turnout", help="turnout groups and sessions")
    actions = turnout.add_subparsers(dest="turnout_command", required=True)
    _group_parser(actions)
    out = actions.add_parser("out", help="turn a group out")
    _actor(out)
    out.add_argument("--group-id", type=int, required=True)
    out.add_argument("--date", required=True, help="yard date YYYY-MM-DD")
    out.add_argument("--out-at", required=True, help="UTC ISO timestamp")
    bring_in = actions.add_parser("in", help="bring a session in")
    _actor(bring_in)
    bring_in.add_argument("--session-id", type=int, required=True)
    bring_in.add_argument("--in-at", required=True, help="UTC ISO timestamp")
    listing = actions.add_parser("list", help="list sessions")
    _list_args(listing, "out_at")
    listing.add_argument("--group-id", type=int)
    listing.add_argument("--date")
    listing.add_argument("--status", choices=SESSION_STATUSES)
    show = actions.add_parser("show", help="show one session")
    show.add_argument("--id", type=int, required=True)


def register_yard_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Attach box/paddock/turnout/yard commands to the root parser."""
    _box_parser(sub)
    _paddock_parser(sub)
    _turnout_parser(sub)
    _yard_parser(sub)


def _handler_for(args: argparse.Namespace) -> Handler:
    tables: dict[str, tuple[dict[str, Handler], str]] = {
        "box": (BOX_HANDLERS, getattr(args, "box_command", "")),
        "paddock": (PADDOCK_HANDLERS, getattr(args, "paddock_command", "")),
        "yard": (YARD_HANDLERS, getattr(args, "yard_command", "")),
    }
    if args.command == "turnout":
        if args.turnout_command == "group":
            handler = GROUP_HANDLERS.get(args.group_command)
        else:
            handler = SESSION_HANDLERS.get(args.turnout_command)
    else:
        table, key = tables[args.command]
        handler = table.get(key)
    if handler is None:  # argparse restricts choices; guards future edits
        raise HooflineError(f"unknown yard command: {args.command}")
    return handler


def _render_value(value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, list):
        return ",".join(str(item) for item in value) or "-"
    if isinstance(value, dict):
        return " ".join(f"{key}={_render_value(item)}" for key, item in value.items())
    return str(value)


def render_payload(payload: dict[str, object]) -> str:
    """Text rendering of exactly the payload fields ``--json`` emits."""
    items = payload.get("items")
    if isinstance(items, list):
        lines = [
            " ".join(f"{key}={_render_value(value)}" for key, value in item.items())
            if isinstance(item, dict) else str(item)
            for item in items
        ]
        lines.append(
            f"total={payload.get('total')} limit={payload.get('limit')}"
            f" offset={payload.get('offset')} has_more={payload.get('has_more')}"
        )
        return "\n".join(lines)
    return "\n".join(f"{key}: {_render_value(value)}" for key, value in payload.items())


def run_yard_command(store: Store, args: argparse.Namespace) -> tuple[dict[str, object], str, int]:
    """Execute one yard command; returns payload, text, exit code."""
    payload = _handler_for(args)(store, args)
    return payload, render_payload(payload), 0
