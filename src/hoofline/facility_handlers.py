"""Dispatch for ``facility`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import facilities
from hoofline.cli_common import Result
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.errors import ValidationError
from hoofline.store import Store


def _handle_asset(store: Store, args: argparse.Namespace) -> Result:
    command = args.asset_command
    if command == "add":
        return _result(facilities.add_asset(
            store, actor=args.actor, kind=args.kind, name=args.name,
            location=args.location, condition=args.condition,
            installed_on=args.installed_on, purchase_cents=args.purchase_cents,
            replacement_cents=args.replacement_cents,
            inspection_interval_days=args.inspection_interval_days,
            status_note=args.status_note))
    if command == "show":
        return _result(facilities.get_asset(store, args.ref))
    if command == "list":
        return _result(facilities.list_assets(
            store, page=_page(args), sort=args.sort, status=args.status,
            kind=args.kind, condition=args.condition, location=args.location))
    if command == "status":
        return _result(facilities.set_asset_status(
            store, actor=args.actor, ref=args.ref, status=args.status, note=args.note))
    if command == "condition":
        return _result(facilities.set_asset_condition(
            store, actor=args.actor, ref=args.ref, condition=args.condition,
            note=args.note))
    raise ValidationError(f"unknown asset command: {command}")


def _handle_contractor(store: Store, args: argparse.Namespace) -> Result:
    command = args.contractor_command
    if command == "add":
        return _result(facilities.add_contractor(
            store, actor=args.actor, name=args.name, trade=args.trade,
            email=args.email, phone=args.phone, hourly_cents=args.hourly_cents,
            insurance_expires_on=args.insurance_expires_on,
            license_no=args.license_no))
    if command == "show":
        return _result(facilities.get_contractor(store, args.ref))
    if command == "list":
        return _result(facilities.list_contractors(
            store, page=_page(args), sort=args.sort, status=args.status,
            trade=args.trade, insured_on=args.insured_on))
    if command == "status":
        return _result(facilities.set_contractor_status(
            store, actor=args.actor, ref=args.ref, status=args.status))
    if command == "insurance":
        return _result(facilities.set_contractor_insurance(
            store, actor=args.actor, ref=args.ref,
            insurance_expires_on=args.insurance_expires_on,
            license_no=args.license_no))
    raise ValidationError(f"unknown contractor command: {command}")
