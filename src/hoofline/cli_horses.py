"""``horse`` CLI commands: parser and handlers. Mutations need
``--actor``; text and ``--json`` render the same payload dict."""

from __future__ import annotations

import argparse
from typing import TypedDict

from hoofline.errors import ValidationError
from hoofline.horse_care import (
    add_flag,
    add_measurement,
    add_note,
    clear_flag,
    list_flags,
    list_measurements,
    list_notes,
)
from hoofline.horse_queries import horse_stats, list_horses, show_horse
from hoofline.horse_records import Share, get_passport, set_passport, set_shares
from hoofline.horses import (
    INITIAL_STATUSES,
    SEXES,
    add_horse,
    transition_horse,
    update_horse,
)
from hoofline.records import Page
from hoofline.store import Store

Result = tuple[dict[str, object], str, int]


def _actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--actor", required=True, help="who is making this change")


def _ref_actor(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("ref")
    _actor(parser)


def _page(parser: argparse.ArgumentParser, sort: str) -> None:
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", default=sort)


def _group(
    actions: argparse._SubParsersAction[argparse.ArgumentParser], name: str, help_text: str
) -> argparse._SubParsersAction[argparse.ArgumentParser]:
    """One nested command group (owner/passport/measure/flag/note)."""
    group = actions.add_parser(name, help=help_text)
    return group.add_subparsers(dest=f"{name}_action", required=True)


def _identity(parser: argparse.ArgumentParser, *, required: bool) -> None:
    for flag in ("--name", "--breed", "--colour"):
        parser.add_argument(flag, required=required)
    parser.add_argument("--sex", required=required, choices=SEXES)
    parser.add_argument("--birth-date", required=required, help="YYYY-MM-DD")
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
    listing.add_argument("--status")
    listing.add_argument("--search")
    update = actions.add_parser("update", help="update identity fields")
    _ref_actor(update)
    _identity(update, required=False)
    _register_more(actions)


def _register_more(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    for name, target in (
        ("arrive", "resident"),
        ("away", "away"),
        ("return", "resident"),
        ("retire", "retired"),
        ("deceased", "deceased"),
    ):
        parser = actions.add_parser(name, help=f"move horse to {target}")
        _ref_actor(parser)
        parser.set_defaults(to_status=target)
        if name == "deceased":
            parser.add_argument("--on", required=True, help="date of death YYYY-MM-DD")
            parser.add_argument("--note", required=True)
    owner_actions = _group(actions, "owner", "ownership shares")
    shares = owner_actions.add_parser("set-shares", help="replace all shares")
    _ref_actor(shares)
    shares.add_argument(
        "--share",
        action="append",
        required=True,
        help="OWNER_ID:SHARE_BP or OWNER_ID:SHARE_BP:primary",
    )
    passport_actions = _group(actions, "passport", "passport and microchip")
    pset = passport_actions.add_parser("set", help="create or replace passport")
    _ref_actor(pset)
    for flag in ("--number", "--issuer", "--issued-on", "--expires-on"):
        pset.add_argument(flag, required=True)
    pset.add_argument("--microchip", required=True, help="exactly 15 digits")
    pshow = passport_actions.add_parser("show", help="show passport")
    pshow.add_argument("ref")
    _register_care(actions)


def _register_care(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    m_actions = _group(actions, "measure", "weight and condition")
    m_add = m_actions.add_parser("add", help="record a measurement")
    _ref_actor(m_add)
    m_add.add_argument("--on", required=True, help="measured date YYYY-MM-DD")
    m_add.add_argument(
        "--weight-kg-x10",
        required=True,
        type=int,
        help="kilograms times ten, e.g. 5125 means 512.5 kg",
    )
    m_add.add_argument("--condition-score", required=True, type=int, help="1-9")
    m_list = m_actions.add_parser("list", help="measurement history")
    m_list.add_argument("ref")
    _page(m_list, "-measured_on")
    f_actions = _group(actions, "flag", "isolation/medical/behaviour flags")
    f_add = f_actions.add_parser("add", help="raise a flag")
    _ref_actor(f_add)
    f_add.add_argument("--kind", required=True)
    f_add.add_argument("--detail", required=True)
    f_clear = f_actions.add_parser("clear", help="clear an active flag")
    _ref_actor(f_clear)
    f_clear.add_argument("--flag-id", required=True, type=int)
    f_list = f_actions.add_parser("list", help="list flags")
    f_list.add_argument("ref")
    f_list.add_argument("--active-only", action="store_true")
    _page(f_list, "-created_at")
    n_actions = _group(actions, "note", "horse notes")
    n_add = n_actions.add_parser("add", help="append a note")
    _ref_actor(n_add)
    n_add.add_argument("--body", required=True)
    n_add.add_argument("--pinned", action="store_true")
    n_list = n_actions.add_parser("list", help="list notes, pinned first")
    n_list.add_argument("ref")
    _page(n_list, "-pinned")
    actions.add_parser("stats", help="horse counts and passport risk")


def _render(payload: dict[str, object]) -> str:
    """Plain-text mirror of the JSON payload (same fields, no extras)."""
    items = payload.get("items")
    if isinstance(items, list):
        lines = []
        for item in items:
            if isinstance(item, dict) and "ref" in item:
                lines.append(f"{item['ref']} {item.get('name', '')} {item.get('status', '')}")
            elif isinstance(item, dict):
                lines.append(
                    " ".join(f"{k}={v}" for k, v in item.items() if not isinstance(v, (dict, list)))
                )
            else:
                lines.append(str(item))
        lines.append(
            f"total {payload.get('total')} limit {payload.get('limit')}"
            f" offset {payload.get('offset')}"
        )
        return "\n".join(lines)
    return "\n".join(f"{key}: {value}" for key, value in payload.items())


def _result(payload: dict[str, object]) -> Result:
    return payload, _render(payload), 0


def _parse_shares(raw: list[str]) -> list[Share]:
    """Parse OWNER:BP[:primary] entries; malformed input is rejected."""
    shares: list[Share] = []
    for entry in raw:
        parts = entry.split(":")
        if len(parts) not in (2, 3) or (len(parts) == 3 and parts[2] != "primary"):
            raise ValidationError("share must be OWNER_ID:SHARE_BP[:primary]", detail=entry)
        try:
            owner_id, share_bp = int(parts[0]), int(parts[1])
        except ValueError:
            raise ValidationError("share owner and bp must be integers", detail=entry) from None
        shares.append((owner_id, share_bp, len(parts) == 3))
    return shares


def _page_args(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


class _IdentityKwargs(TypedDict):
    name: str
    breed: str
    sex: str
    birth_date: str
    colour: str
    height_cm: int


def _identity_kwargs(args: argparse.Namespace) -> _IdentityKwargs:
    return {
        "name": args.name,
        "breed": args.breed,
        "sex": args.sex,
        "birth_date": args.birth_date,
        "colour": args.colour,
        "height_cm": args.height_cm,
    }


def run_horse_command(store: Store, args: argparse.Namespace) -> Result:
    """Dispatch one parsed ``horse`` command against an open store."""
    action = args.horse_action
    if action == "add":
        return _result(
            add_horse(store, actor=args.actor, status=args.status, **_identity_kwargs(args))
        )
    if action == "show":
        return _result(show_horse(store, args.ref))
    if action == "list":
        return _result(
            list_horses(
                store, page=_page_args(args), sort=args.sort, status=args.status, search=args.search
            )
        )
    if action == "update":
        return _result(update_horse(store, args.ref, actor=args.actor, **_identity_kwargs(args)))
    if action in ("arrive", "away", "return", "retire", "deceased"):
        return _result(
            transition_horse(
                store,
                args.ref,
                actor=args.actor,
                to_status=args.to_status,
                deceased_on=getattr(args, "on", None),
                deceased_note=getattr(args, "note", None),
            )
        )
    if action == "stats":
        return _result(horse_stats(store))
    if action == "owner":
        owners = set_shares(store, args.ref, actor=args.actor, shares=_parse_shares(args.share))
        return _result({"ref": args.ref, "owners": owners})
    if action == "passport":
        if args.passport_action == "show":
            return _result(get_passport(store, args.ref))
        return _result(
            set_passport(
                store,
                args.ref,
                actor=args.actor,
                number=args.number,
                issuer=args.issuer,
                issued_on=args.issued_on,
                expires_on=args.expires_on,
                microchip=args.microchip,
            )
        )
    return _run_care(store, args)


def _run_care(store: Store, args: argparse.Namespace) -> Result:
    """Dispatch measure/flag/note subcommands."""
    action = args.horse_action
    if action == "measure":
        if args.measure_action == "add":
            return _result(
                add_measurement(
                    store,
                    args.ref,
                    actor=args.actor,
                    measured_on=args.on,
                    weight_kg_x10=args.weight_kg_x10,
                    condition_score=args.condition_score,
                )
            )
        return _result(list_measurements(store, args.ref, page=_page_args(args), sort=args.sort))
    if action == "flag":
        if args.flag_action == "add":
            return _result(
                add_flag(store, args.ref, actor=args.actor, kind=args.kind, detail=args.detail)
            )
        if args.flag_action == "clear":
            return _result(clear_flag(store, args.ref, actor=args.actor, flag_id=args.flag_id))
        return _result(
            list_flags(
                store, args.ref, page=_page_args(args), active_only=args.active_only, sort=args.sort
            )
        )
    if action == "note":
        if args.note_action == "add":
            return _result(
                add_note(store, args.ref, actor=args.actor, body=args.body, pinned=args.pinned)
            )
        return _result(list_notes(store, args.ref, page=_page_args(args), sort=args.sort))
    raise ValidationError("unknown horse command", detail=str(action))
