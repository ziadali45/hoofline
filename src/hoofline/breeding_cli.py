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
