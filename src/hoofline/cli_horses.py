"""``horse`` CLI commands: parser and handlers. Mutations need
``--actor``; text and ``--json`` render the same payload dict."""

from __future__ import annotations

import argparse

from hoofline.errors import ValidationError
from hoofline.horse_care import add_flag, add_measurement, add_note, clear_flag
from hoofline.horse_care import list_flags, list_measurements, list_notes
from hoofline.horse_records import Share, get_passport, set_passport, set_shares
from hoofline.horses import INITIAL_STATUSES, SEXES, add_horse, horse_stats
from hoofline.horses import list_horses, show_horse, transition_horse, update_horse
from hoofline.records import Page
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is making this change")


def _page(parser: argparse.ArgumentParser, sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=sort)


def _identity(parser: argparse.ArgumentParser, *, required: bool) -> None:
    parser.add_argument("--name", required=required)
    parser.add_argument("--breed", required=required)
    parser.add_argument("--sex", required=required, choices=SEXES)
    parser.add_argument("--birth-date", required=required, help="YYYY-MM-DD")
    parser.add_argument("--colour", required=required)
    parser.add_argument("--height-cm", required=required, type=int)


def register_horse_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``horse`` command tree to the top-level parser."""
    horse = sub.add_parser("horse", help="horses, shares, passports, measurements")
    actions = horse.add_subparsers(dest="horse_action", required=True)
    add = actions.add_parser("add", help="create a horse")
    _actor(add)
    _identity(add, required=True)
    add.add_argument("--status", required=True, choices=INITIAL_STATUSES)
    show = actions.add_parser("show", help="show one horse with related records")
    show.add_argument("ref")
    listing = actions.add_parser("list", help="list horses")
    _page(listing, "name")
    listing.add_argument("--status"); listing.add_argument("--search")  # fmt: skip
    update = actions.add_parser("update", help="update identity fields")
    update.add_argument("ref")
    _actor(update)
    _identity(update, required=False)
    _register_more(actions)



def _register_more(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    for name, target in (("arrive", "resident"), ("away", "away"),
                         ("return", "resident"), ("retire", "retired"),
                         ("deceased", "deceased")):
        parser = actions.add_parser(name, help=f"move horse to {target}")
        parser.add_argument("ref")
        _actor(parser)
        parser.set_defaults(to_status=target)
        if name == "deceased":
            parser.add_argument("--on", required=True, help="date of death YYYY-MM-DD")
            parser.add_argument("--note", required=True)
    owner = actions.add_parser("owner", help="ownership shares")
    owner_actions = owner.add_subparsers(dest="owner_action", required=True)
    shares = owner_actions.add_parser("set-shares", help="replace all shares")
    shares.add_argument("ref")
    _actor(shares)
    shares.add_argument("--share", action="append", required=True,
                        help="OWNER_ID:SHARE_BP or OWNER_ID:SHARE_BP:primary")
    passport = actions.add_parser("passport", help="passport and microchip")
    passport_actions = passport.add_subparsers(dest="passport_action", required=True)
    pset = passport_actions.add_parser("set", help="create or replace passport")
    pset.add_argument("ref")
    _actor(pset)
    pset.add_argument("--number", required=True)
    pset.add_argument("--issuer", required=True)
    pset.add_argument("--issued-on", required=True)
    pset.add_argument("--expires-on", required=True)
    pset.add_argument("--microchip", required=True, help="exactly 15 digits")
    pshow = passport_actions.add_parser("show", help="show passport")
    pshow.add_argument("ref")
    _register_care(actions)
