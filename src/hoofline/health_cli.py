"""CLI parsers for professionals, visits, and health records.

Commands: ``pro``, ``visit``, ``vacc``, ``worm``, plus ``health
event|due|metrics`` nested under the existing top-level ``health``
command (bare ``health`` still prints the system health report).
Global flags precede the subcommand; ``--json`` mirrors text fields
exactly. Mutations require a non-blank ``--actor``; lists take
``--limit/--offset/--sort`` with allow-listed sort fields.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from hoofline import health_records as health
from hoofline.feed_cli import _render
from hoofline.records import Page

Result = tuple[dict[str, object], str, int]


def result_of(payload: dict[str, object]) -> Result:
    """JSON payload plus its exact text mirror."""
    return payload, _render(payload), 0


def page_of_args(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def today_of(args: argparse.Namespace) -> str:
    """Explicit --today, else current UTC date (echoed in payloads)."""
    if args.today is not None:
        return str(args.today)
    return datetime.now(timezone.utc).date().isoformat()


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is performing this")


def _page(parser: argparse.ArgumentParser, default_sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=default_sort)


def _due_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--today", help="YYYY-MM-DD (default: current UTC date)")
    parser.add_argument("--window-days", type=int, default=14)
    parser.add_argument("--horse-id", type=int)


def _add_pro_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    pro = sub.add_parser("pro", help="farriers, vets, dentists, physios")
    commands = pro.add_subparsers(dest="pro_command", required=True)
    add = commands.add_parser("add", help="add a professional")
    _actor(add)
    add.add_argument("--kind", required=True, choices=health.PRO_KINDS)
    add.add_argument("--name", required=True)
    add.add_argument("--practice")
    add.add_argument("--phone")
    add.add_argument("--email")
    show = commands.add_parser("show", help="show one professional")
    show.add_argument("ref")
    listing = commands.add_parser("list", help="list professionals")
    listing.add_argument("--kind", choices=health.PRO_KINDS)
    listing.add_argument("--status", choices=health.PRO_STATUSES)
    _page(listing, "name")
    update = commands.add_parser("update", help="update a professional")
    _actor(update)
    update.add_argument("ref")
    update.add_argument("--name")
    update.add_argument("--practice")
    update.add_argument("--phone")
    update.add_argument("--email")
    archive = commands.add_parser("archive", help="archive a professional")
    _actor(archive)
    archive.add_argument("ref")


def _visit_ref(
    commands: argparse._SubParsersAction, name: str, help_text: str
) -> argparse.ArgumentParser:  # type: ignore[type-arg]
    parser = commands.add_parser(name, help=help_text)
    _actor(parser)
    parser.add_argument("ref")
    return parser


def _add_visit_parser(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    visit = sub.add_parser("visit", help="professional visits")
    commands = visit.add_subparsers(dest="visit_command", required=True)
    schedule = commands.add_parser("schedule", help="schedule a visit")
    _actor(schedule)
    schedule.add_argument("--horse-id", type=int, required=True)
    schedule.add_argument("--professional", required=True, help="PRO- reference")
    schedule.add_argument("--scheduled-at", required=True, help="ISO datetime with timezone")
    schedule.add_argument("--duration-min", type=int, required=True)
    schedule.add_argument("--kind", required=True, choices=health.VISIT_KINDS)
    _visit_ref(commands, "confirm", "confirm a scheduled visit")
    complete = _visit_ref(commands, "complete", "complete a confirmed visit")
    complete.add_argument("--findings", required=True)
    complete.add_argument("--cost-cents", type=int, required=True)
    complete.add_argument("--completed-at", help="ISO datetime with timezone")
    complete.add_argument("--interval-days", type=int)
    complete.add_argument("--next-due-on", help="YYYY-MM-DD")
    complete.add_argument("--bill", action="store_true")
    complete.add_argument("--bill-owner-id", type=int)
    cancel = _visit_ref(commands, "cancel", "cancel a visit")
    cancel.add_argument("--reason", required=True)
    _visit_ref(commands, "no-show", "mark a scheduled visit no-show")
    reschedule = _visit_ref(commands, "reschedule", "cancel and rebook a visit")
    reschedule.add_argument("--scheduled-at", required=True)
    reschedule.add_argument("--duration-min", type=int, required=True)
    reschedule.add_argument("--reason", required=True)
    show = commands.add_parser("show", help="show one visit")
    show.add_argument("ref")
    listing = commands.add_parser("list", help="list visits")
    listing.add_argument("--horse-id", type=int)
    listing.add_argument("--professional", help="PRO- reference")
    listing.add_argument("--status", choices=health.VISIT_STATUSES)
    listing.add_argument("--kind", choices=health.VISIT_KINDS)
    _page(listing, "scheduled_at")


def _programme_args(parser: argparse.ArgumentParser, label: str) -> None:
    _actor(parser)
    parser.add_argument("--horse-id", type=int, required=True)
    parser.add_argument(f"--{label}", required=True)


def _add_programme_parser(
    sub: argparse._SubParsersAction,
    name: str,
    label: str,
    help_text: str,  # type: ignore[type-arg]
) -> None:
    root = sub.add_parser(name, help=help_text)
    commands = root.add_subparsers(dest=f"{name}_command", required=True)
    programme = commands.add_parser("programme", help=f"{help_text} programmes")
    prog = programme.add_subparsers(dest="programme_command", required=True)
    set_cmd = prog.add_parser("set", help="create or update a programme")
    _programme_args(set_cmd, label)
    set_cmd.add_argument("--interval-days", type=int, required=True)
    set_cmd.add_argument("--last-on", help="YYYY-MM-DD")
    set_cmd.add_argument("--next-due-on", help="YYYY-MM-DD")
    listing = prog.add_parser("list", help="list programmes")
    listing.add_argument("--horse-id", type=int)
    listing.add_argument("--status", choices=("active", "archived"))
    _page(listing, "next_due_on")
    archive = prog.add_parser("archive", help="archive a programme")
    _programme_args(archive, label)
    record = commands.add_parser("record", help="record a dose")
    _programme_args(record, label)
    record.add_argument("--given-on", required=True, help="YYYY-MM-DD")
    if name == "vacc":
        record.add_argument("--batch", required=True)
        record.add_argument("--given-by", required=True)
    else:
        record.add_argument("--dose-mg", type=int, required=True)
        record.add_argument("--weight-kg-x10", type=int, required=True)
    due = commands.add_parser("due", help="programmes due in window")
    _due_args(due)
    records = commands.add_parser("records", help="dose history")
    records.add_argument("--horse-id", type=int)
    _page(records, "-given_on")


def add_health_subcommands(health_parser: argparse.ArgumentParser) -> None:
    """Nest event/due/metrics under the existing ``health`` command."""
    commands = health_parser.add_subparsers(dest="health_command")
    event = commands.add_parser("event", help="per-horse health events")
    event_commands = event.add_subparsers(dest="event_command", required=True)
    add = event_commands.add_parser("add", help="append a health event")
    _actor(add)
    add.add_argument("--horse-id", type=int, required=True)
    add.add_argument("--kind", required=True, choices=health.EVENT_KINDS)
    add.add_argument("--detail", required=True)
    add.add_argument("--severity", type=int, required=True, help="1-5")
    add.add_argument("--at", help="ISO datetime with timezone")
    add.add_argument("--visit", help="VIS- reference")
    listing = event_commands.add_parser("list", help="list health events")
    listing.add_argument("--horse-id", type=int)
    listing.add_argument("--kind", choices=health.EVENT_KINDS)
    listing.add_argument("--min-severity", type=int)
    _page(listing, "-at")
    due = commands.add_parser("due", help="vacc, worm, and visit due list")
    _due_args(due)
    metrics = commands.add_parser("metrics", help="aggregate health metrics")
    metrics.add_argument("--today", help="YYYY-MM-DD (default: current UTC date)")


def add_health_commands(sub: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """Register ``pro``, ``visit``, ``vacc``, and ``worm`` parsers."""
    _add_pro_parser(sub)
    _add_visit_parser(sub)
    _add_programme_parser(sub, "vacc", "vaccine", "vaccination")
    _add_programme_parser(sub, "worm", "product", "worming")
