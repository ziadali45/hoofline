"""CLI parsers for ``facility`` (assets to costs and reports).

Global flags precede the subcommand: ``hoofline --db yard.db
--json facility asset list``. Text mirrors JSON exactly;
mutations require ``--actor``. Handlers:
:mod:`hoofline.facility_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import facilities
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import page_args as _page_args
from hoofline.cli_common import ref_command as _ref


def _sub(commands: argparse._SubParsersAction, name: str,  # type: ignore[type-arg]
         help_text: str) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    parser = commands.add_parser(name, help=help_text)
    return parser.add_subparsers(dest=f"{name}_command", required=True)


def _asset_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "asset", "facility assets")
    add = sub.add_parser("add", help="add an asset")
    _actor(add)
    add.add_argument("--kind", required=True, choices=facilities.ASSET_KINDS)
    add.add_argument("--name", required=True)
    add.add_argument("--location", required=True)
    add.add_argument("--condition", default="good", choices=facilities.ASSET_CONDITIONS)
    add.add_argument("--installed-on", required=True, help="YYYY-MM-DD")
    add.add_argument("--purchase-cents", type=int, required=True)
    add.add_argument("--replacement-cents", type=int, required=True)
    add.add_argument("--inspection-interval-days", type=int)
    add.add_argument("--status-note", help="required when condition is unsafe")
    _ref(sub, "show", "show one asset")
    listing = sub.add_parser("list", help="list assets")
    listing.add_argument("--status", choices=facilities.ASSET_STATUSES)
    listing.add_argument("--kind", choices=facilities.ASSET_KINDS)
    listing.add_argument("--condition", choices=facilities.ASSET_CONDITIONS)
    listing.add_argument("--location")
    _page_args(listing, "name")
    status = _ref(sub, "status", "move asset status", actor=True)
    status.add_argument("--status", required=True, choices=facilities.ASSET_STATUSES)
    status.add_argument("--note", help="required for out_of_service")
    condition = _ref(sub, "condition", "grade asset condition", actor=True)
    condition.add_argument("--condition", required=True,
                           choices=facilities.ASSET_CONDITIONS)
    condition.add_argument("--note", help="required when unsafe")


def _contractor_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "contractor", "facility contractors")
    add = sub.add_parser("add", help="add a contractor")
    _actor(add)
    add.add_argument("--name", required=True)
    add.add_argument("--trade", required=True, choices=facilities.TRADES)
    add.add_argument("--email")
    add.add_argument("--phone", help="+ followed by 7-15 digits")
    add.add_argument("--hourly-cents", type=int, required=True)
    add.add_argument("--insurance-expires-on", help="YYYY-MM-DD")
    add.add_argument("--license-no")
    _ref(sub, "show", "show one contractor")
    listing = sub.add_parser("list", help="list contractors")
    listing.add_argument("--status", choices=facilities.CONTRACTOR_STATUSES)
    listing.add_argument("--trade", choices=facilities.TRADES)
    listing.add_argument("--insured-on", help="YYYY-MM-DD cover must include")
    _page_args(listing, "name")
    status = _ref(sub, "status", "move contractor status", actor=True)
    status.add_argument("--status", required=True, choices=facilities.CONTRACTOR_STATUSES)
    insurance = _ref(sub, "insurance", "record insurance/licence", actor=True)
    insurance.add_argument("--insurance-expires-on", help="YYYY-MM-DD")
    insurance.add_argument("--license-no")


def _work_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "work", "facility work orders")
    add = sub.add_parser("add", help="raise a work order")
    _actor(add)
    add.add_argument("--asset", required=True, help="asset ref")
    add.add_argument("--title", required=True)
    add.add_argument("--description")
    add.add_argument("--priority", default="normal", choices=facilities.PRIORITIES)
    add.add_argument("--due-on", required=True, help="YYYY-MM-DD")
    add.add_argument("--estimated-cents", type=int, required=True)
    show = _ref(sub, "show", "show one work order")
    show.add_argument("--today", help="YYYY-MM-DD for the overdue flag")
    listing = sub.add_parser("list", help="list work orders")
    listing.add_argument("--status", choices=facilities.WORK_STATUSES)
    listing.add_argument("--priority", choices=facilities.PRIORITIES)
    listing.add_argument("--asset", help="asset ref filter")
    listing.add_argument("--contractor", help="contractor ref filter")
    listing.add_argument("--overdue-on", help="YYYY-MM-DD")
    _page_args(listing, "due_on")
    assign = _ref(sub, "assign", "assign a contractor and day", actor=True)
    assign.add_argument("--contractor", required=True, help="contractor ref")
    assign.add_argument("--scheduled-on", required=True, help="YYYY-MM-DD")
    _ref(sub, "unassign", "return to open", actor=True)
    start = _ref(sub, "start", "start or resume work", actor=True)
    start.add_argument("--at", help="ISO datetime with timezone")
    hold = _ref(sub, "hold", "hold in-progress work", actor=True)
    hold.add_argument("--reason", required=True)
    complete = _ref(sub, "complete", "complete work with a note", actor=True)
    complete.add_argument("--note", required=True)
    complete.add_argument("--at", help="ISO datetime with timezone")
    cancel = _ref(sub, "cancel", "cancel work with a reason", actor=True)
    cancel.add_argument("--reason", required=True)


def _inspection_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "inspection", "facility inspections")
    schedule = sub.add_parser("schedule", help="schedule an inspection")
    _actor(schedule)
    schedule.add_argument("--asset", required=True, help="asset ref")
    schedule.add_argument("--kind", required=True, choices=facilities.INSPECTION_KINDS)
    schedule.add_argument("--scheduled-on", required=True, help="YYYY-MM-DD")
    schedule.add_argument("--inspector", required=True)
    show = _ref(sub, "show", "show one inspection")
    show.add_argument("--today", help="YYYY-MM-DD for the overdue flag")
    listing = sub.add_parser("list", help="list inspections")
    listing.add_argument("--status", choices=facilities.INSPECTION_STATUSES)
    listing.add_argument("--kind", choices=facilities.INSPECTION_KINDS)
    listing.add_argument("--result", choices=facilities.INSPECTION_RESULTS)
    listing.add_argument("--asset", help="asset ref filter")
    listing.add_argument("--overdue-on", help="YYYY-MM-DD")
    _page_args(listing, "scheduled_on")
    complete = _ref(sub, "complete", "complete an inspection", actor=True)
    complete.add_argument("--result", required=True,
                          choices=facilities.INSPECTION_RESULTS)
    complete.add_argument("--completed-on", required=True, help="YYYY-MM-DD")
    complete.add_argument("--findings", help="required for fail/advisory")
    complete.add_argument("--raise-work", action="store_true",
                          help="failed inspection raises follow-up work")
    complete.add_argument("--estimated-cents", type=int, default=0)
    cancel = _ref(sub, "cancel", "cancel an inspection", actor=True)
    cancel.add_argument("--reason", required=True)
