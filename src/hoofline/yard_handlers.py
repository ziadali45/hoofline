"""CLI handlers for boxes, paddocks, turnout, and yard reports.

Each handler takes the open store plus parsed args and returns the
payload dict; ``--json`` prints it verbatim and text output renders
the same fields, so the two never drift. Mutations require
``--actor`` (argparse) and the service layer rejects blank actors.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from hoofline.assignments import assign_box, list_assignments, unassign_box
from hoofline.boxes import add_box, get_box, list_boxes, set_box_status
from hoofline.paddocks import add_paddock, get_paddock, list_paddocks, set_paddock_status
from hoofline.records import Page
from hoofline.store import Store
from hoofline.turnout import (
    add_horse,
    archive_group,
    create_group,
    get_group,
    list_groups,
    remove_horse,
)
from hoofline.turnout_sessions import get_session, list_sessions, turnout_in, turnout_out
from hoofline.yard_report import occupancy, yard_health, yard_metrics

Handler = Callable[[Store, argparse.Namespace], dict[str, object]]


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


BOX_HANDLERS: dict[str, Handler] = {
    "add": lambda store, args: add_box(
        store,
        actor=args.actor,
        barn=args.barn,
        name=args.name,
        size_m2_x10=args.size_m2_x10,
        kind=args.kind,
    ),
    "list": lambda store, args: list_boxes(
        store,
        page=_page(args),
        sort=args.sort,
        status=args.status,
        barn=args.barn,
        kind=args.kind,
        on_date=args.on_date,
    ),
    "show": lambda store, args: get_box(store, args.id),
    "assign": lambda store, args: assign_box(
        store,
        actor=args.actor,
        box_id=args.box_id,
        horse_id=args.horse_id,
        from_date=args.from_date,
        to_date=args.to_date,
        horse_isolation=args.horse_isolation,
    ),
    "unassign": lambda store, args: unassign_box(
        store,
        actor=args.actor,
        assignment_id=args.assignment_id,
        to_date=args.to_date,
    ),
    "assignments": lambda store, args: list_assignments(
        store,
        page=_page(args),
        sort=args.sort,
        box_id=args.box_id,
        horse_id=args.horse_id,
        status=args.status,
    ),
    "maintenance": lambda store, args: set_box_status(
        store,
        actor=args.actor,
        box_id=args.id,
        target="maintenance",
        on_date=args.on_date,
    ),
    "reopen": lambda store, args: set_box_status(
        store,
        actor=args.actor,
        box_id=args.id,
        target="available",
        on_date=args.on_date,
    ),
    "retire": lambda store, args: set_box_status(
        store,
        actor=args.actor,
        box_id=args.id,
        target="retired",
        on_date=args.on_date,
    ),
}


PADDOCK_HANDLERS: dict[str, Handler] = {
    "add": lambda store, args: add_paddock(
        store,
        actor=args.actor,
        name=args.name,
        area_m2=args.area_m2,
        capacity_horses=args.capacity_horses,
        surface=args.surface,
    ),
    "list": lambda store, args: list_paddocks(
        store,
        page=_page(args),
        sort=args.sort,
        status=args.status,
        surface=args.surface,
    ),
    "show": lambda store, args: get_paddock(store, args.id),
    "rest": lambda store, args: set_paddock_status(
        store, actor=args.actor, paddock_id=args.id, target="resting"
    ),
    "reopen": lambda store, args: set_paddock_status(
        store, actor=args.actor, paddock_id=args.id, target="open"
    ),
    "retire": lambda store, args: set_paddock_status(
        store, actor=args.actor, paddock_id=args.id, target="retired"
    ),
}

GROUP_HANDLERS: dict[str, Handler] = {
    "create": lambda store, args: create_group(
        store, actor=args.actor, name=args.name, paddock_id=args.paddock_id
    ),
    "list": lambda store, args: list_groups(
        store,
        page=_page(args),
        sort=args.sort,
        paddock_id=args.paddock_id,
        status=args.status,
    ),
    "show": lambda store, args: get_group(store, args.id),
    "add-horse": lambda store, args: add_horse(
        store, actor=args.actor, group_id=args.group_id, horse_id=args.horse_id
    ),
    "remove-horse": lambda store, args: remove_horse(
        store, actor=args.actor, group_id=args.group_id, horse_id=args.horse_id
    ),
    "archive": lambda store, args: archive_group(store, actor=args.actor, group_id=args.id),
}


SESSION_HANDLERS: dict[str, Handler] = {
    "out": lambda store, args: turnout_out(
        store,
        actor=args.actor,
        group_id=args.group_id,
        yard_date=args.date,
        out_at=args.out_at,
    ),
    "in": lambda store, args: turnout_in(
        store, actor=args.actor, session_id=args.session_id, in_at=args.in_at
    ),
    "list": lambda store, args: list_sessions(
        store,
        page=_page(args),
        sort=args.sort,
        group_id=args.group_id,
        yard_date=args.date,
        status=args.status,
    ),
    "show": lambda store, args: get_session(store, args.id),
}

YARD_HANDLERS: dict[str, Handler] = {
    "occupancy": lambda store, args: occupancy(store, on_date=args.on_date),
    "metrics": lambda store, _args: yard_metrics(store),
    "health": lambda store, args: yard_health(store, on_date=args.on_date),
}
