"""CLI parsers for ``breeding`` (profiles to foal registration).

Global flags precede the subcommand: ``hoofline --db yard.db
--json breeding covering list``. Text mirrors JSON exactly;
mutations require ``--actor``. Handlers:
:mod:`hoofline.breeding_handlers`.
"""

from __future__ import annotations

import argparse

from hoofline import breeding
from hoofline.cli_common import actor_arg as _actor
from hoofline.cli_common import listing_command as _listing
from hoofline.cli_common import reason_command as _reason
from hoofline.cli_common import ref_command as _ref
from hoofline.cli_common import sub_commands as _sub


def _profile_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "profile", "mare/stallion breeding profiles")
    add = sub.add_parser("add", help="enrol a mare or stallion")
    _actor(add)
    add.add_argument("--horse", required=True, help="horse ref")
    add.add_argument("--role", required=True, choices=breeding.PROFILE_ROLES)
    add.add_argument("--stud-fee-cents", type=int, default=0)
    add.add_argument("--season-cap", type=int)
    add.add_argument("--available-from", help="YYYY-MM-DD")
    add.add_argument("--available-to", help="YYYY-MM-DD")
    _ref(sub, "show", "show one profile")
    listing = _listing(sub, "list profiles", "horse")
    listing.add_argument("--role", choices=breeding.PROFILE_ROLES)
    listing.add_argument("--status", choices=breeding.PROFILE_STATUSES)
    listing.add_argument("--horse", help="horse ref filter")
    listing.add_argument("--available-on", help="YYYY-MM-DD active window")
    status = _ref(sub, "status", "move profile status", actor=True)
    status.add_argument("--status", required=True,
                        choices=breeding.PROFILE_STATUSES)
    status.add_argument("--note", help="required unless active")
    terms = _ref(sub, "terms", "replace fee/cap/window", actor=True)
    terms.add_argument("--stud-fee-cents", type=int, required=True)
    terms.add_argument("--season-cap", type=int)
    terms.add_argument("--available-from", help="YYYY-MM-DD")
    terms.add_argument("--available-to", help="YYYY-MM-DD")


def _covering_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "covering", "mare/stallion coverings")
    book = sub.add_parser("book", help="book a covering")
    _actor(book)
    book.add_argument("--mare", required=True, help="mare horse ref")
    book.add_argument("--stallion", required=True, help="stallion horse ref")
    book.add_argument("--covering-on", required=True, help="YYYY-MM-DD")
    book.add_argument("--method", default="natural",
                      choices=breeding.COVERING_METHODS)
    book.add_argument("--fee-cents", type=int,
                      help="default: snapshot the stud fee")
    book.add_argument("--notes")
    _ref(sub, "show", "show one covering")
    listing = _listing(sub, "list coverings", "covering_on")
    listing.add_argument("--status", choices=breeding.COVERING_STATUSES)
    listing.add_argument("--method", choices=breeding.COVERING_METHODS)
    listing.add_argument("--mare", help="mare ref filter")
    listing.add_argument("--stallion", help="stallion ref filter")
    listing.add_argument("--from", dest="from_on", help="YYYY-MM-DD inclusive")
    listing.add_argument("--to", dest="to_on", help="YYYY-MM-DD inclusive")
    complete = _ref(sub, "complete", "complete a booked covering", actor=True)
    complete.add_argument("--covering-on", help="actual YYYY-MM-DD if changed")
    _reason(sub, "cancel", "cancel a booked covering")


def _check_parser(commands: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    sub = _sub(commands, "check", "pregnancy checks")
    record = sub.add_parser("record", help="record a pregnancy check")
    _actor(record)
    record.add_argument("--covering", required=True, help="covering ref")
    record.add_argument("--checked-on", required=True, help="YYYY-MM-DD")
    record.add_argument("--method", required=True,
                        choices=breeding.CHECK_METHODS)
    record.add_argument("--result", required=True,
                        choices=breeding.CHECK_RESULTS)
    record.add_argument("--next-check-on", help="YYYY-MM-DD")
    record.add_argument("--note")
    _ref(sub, "show", "show one pregnancy check")
    listing = _listing(sub, "list pregnancy checks", "checked_on")
    listing.add_argument("--result", choices=breeding.CHECK_RESULTS)
    listing.add_argument("--method", choices=breeding.CHECK_METHODS)
    listing.add_argument("--covering", help="covering ref filter")
    listing.add_argument("--mare", help="mare ref filter")
