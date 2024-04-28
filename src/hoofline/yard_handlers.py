"""CLI handlers for boxes, paddocks, turnout, and yard reports.

Each handler takes the open store plus parsed args and returns the
payload dict; ``--json`` prints it verbatim and text output renders
the same fields, so the two never drift. Mutations require
``--actor`` (argparse) and the service layer rejects blank actors.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from hoofline.boxes import (
    add_box,
    assign_box,
    get_box,
    list_assignments,
    list_boxes,
    set_box_status,
    unassign_box,
)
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
