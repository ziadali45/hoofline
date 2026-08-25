"""Dispatch for ``facility`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import facilities
from hoofline.cli_common import Result, migrated_store, unknown_command
from hoofline.cli_common import page_of as _page
from hoofline.cli_common import result as _result
from hoofline.cli_common import today_from_args as _today
from hoofline.store import Store


def _handle_asset(store: Store, args: argparse.Namespace) -> Result:
    command = args.asset_command
    if command == "add":
        return _result(
            facilities.add_asset(
                store,
                actor=args.actor,
                kind=args.kind,
                name=args.name,
                location=args.location,
                condition=args.condition,
                installed_on=args.installed_on,
                purchase_cents=args.purchase_cents,
                replacement_cents=args.replacement_cents,
                inspection_interval_days=args.inspection_interval_days,
                status_note=args.status_note,
            )
        )
    if command == "show":
        return _result(facilities.get_asset(store, args.ref))
    if command == "list":
        return _result(
            facilities.list_assets(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                kind=args.kind,
                condition=args.condition,
                location=args.location,
            )
        )
    if command == "status":
        return _result(
            facilities.set_asset_status(
                store, actor=args.actor, ref=args.ref, status=args.status, note=args.note
            )
        )
    if command == "condition":
        return _result(
            facilities.set_asset_condition(
                store, actor=args.actor, ref=args.ref, condition=args.condition, note=args.note
            )
        )
    raise unknown_command("asset", command)


def _handle_contractor(store: Store, args: argparse.Namespace) -> Result:
    command = args.contractor_command
    if command == "add":
        return _result(
            facilities.add_contractor(
                store,
                actor=args.actor,
                name=args.name,
                trade=args.trade,
                email=args.email,
                phone=args.phone,
                hourly_cents=args.hourly_cents,
                insurance_expires_on=args.insurance_expires_on,
                license_no=args.license_no,
            )
        )
    if command == "show":
        return _result(facilities.get_contractor(store, args.ref))
    if command == "list":
        return _result(
            facilities.list_contractors(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                trade=args.trade,
                insured_on=args.insured_on,
            )
        )
    if command == "status":
        return _result(
            facilities.set_contractor_status(
                store, actor=args.actor, ref=args.ref, status=args.status
            )
        )
    if command == "insurance":
        return _result(
            facilities.set_contractor_insurance(
                store,
                actor=args.actor,
                ref=args.ref,
                insurance_expires_on=args.insurance_expires_on,
                license_no=args.license_no,
            )
        )
    raise unknown_command("contractor", command)


def _handle_work(store: Store, args: argparse.Namespace) -> Result:
    command = args.work_command
    if command == "add":
        return _result(
            facilities.add_work_order(
                store,
                actor=args.actor,
                asset_ref=args.asset,
                title=args.title,
                description=args.description,
                priority=args.priority,
                due_on=args.due_on,
                estimated_cents=args.estimated_cents,
            )
        )
    if command == "show":
        return _result(facilities.get_work_order(store, args.ref, today=args.today))
    if command == "list":
        return _result(
            facilities.list_work_orders(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                priority=args.priority,
                asset_ref=args.asset,
                contractor_ref=args.contractor,
                overdue_on=args.overdue_on,
            )
        )
    if command == "assign":
        return _result(
            facilities.assign_work_order(
                store,
                actor=args.actor,
                ref=args.ref,
                contractor_ref=args.contractor,
                scheduled_on=args.scheduled_on,
            )
        )
    if command == "unassign":
        return _result(facilities.unassign_work_order(store, actor=args.actor, ref=args.ref))
    if command == "start":
        return _result(
            facilities.start_work_order(store, actor=args.actor, ref=args.ref, at=args.at)
        )
    if command == "hold":
        return _result(
            facilities.hold_work_order(store, actor=args.actor, ref=args.ref, reason=args.reason)
        )
    if command == "complete":
        return _result(
            facilities.complete_work_order(
                store, actor=args.actor, ref=args.ref, note=args.note, at=args.at
            )
        )
    if command == "cancel":
        return _result(
            facilities.cancel_work_order(store, actor=args.actor, ref=args.ref, reason=args.reason)
        )
    raise unknown_command("work", command)


def _handle_inspection(store: Store, args: argparse.Namespace) -> Result:
    command = args.inspection_command
    if command == "schedule":
        return _result(
            facilities.schedule_inspection(
                store,
                actor=args.actor,
                asset_ref=args.asset,
                kind=args.kind,
                scheduled_on=args.scheduled_on,
                inspector=args.inspector,
            )
        )
    if command == "show":
        return _result(facilities.get_inspection(store, args.ref, today=args.today))
    if command == "list":
        return _result(
            facilities.list_inspections(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                kind=args.kind,
                result=args.result,
                asset_ref=args.asset,
                overdue_on=args.overdue_on,
            )
        )
    if command == "complete":
        return _result(
            facilities.complete_inspection(
                store,
                actor=args.actor,
                ref=args.ref,
                result=args.result,
                completed_on=args.completed_on,
                findings=args.findings,
                raise_work=args.raise_work,
                estimated_cents=args.estimated_cents,
            )
        )
    if command == "cancel":
        return _result(
            facilities.cancel_inspection(store, actor=args.actor, ref=args.ref, reason=args.reason)
        )
    raise unknown_command("inspection", command)


def _handle_cost(store: Store, args: argparse.Namespace) -> Result:
    command = args.cost_command
    if command == "add":
        return _result(
            facilities.add_cost(
                store,
                actor=args.actor,
                asset_ref=args.asset,
                work_ref=args.work,
                contractor_ref=args.contractor,
                kind=args.kind,
                amount_cents=args.amount_cents,
                incurred_on=args.incurred_on,
                description=args.description,
                invoice_ref=args.invoice_ref,
            )
        )
    if command == "show":
        return _result(facilities.get_cost(store, args.ref))
    if command == "list":
        return _result(
            facilities.list_costs(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                kind=args.kind,
                asset_ref=args.asset,
                work_ref=args.work,
                contractor_ref=args.contractor,
                from_on=args.from_on,
                to_on=args.to_on,
            )
        )
    if command == "void":
        return _result(
            facilities.void_cost(store, actor=args.actor, ref=args.ref, reason=args.reason)
        )
    raise unknown_command("cost", command)


_HANDLERS = {"asset": _handle_asset, "contractor": _handle_contractor,
             "work": _handle_work, "inspection": _handle_inspection,
             "cost": _handle_cost}


def _handle_facility(store: Store, args: argparse.Namespace) -> Result:
    command = args.facility_command
    handler = _HANDLERS.get(command)
    if handler is not None:
        return handler(store, args)
    if command == "overdue":
        return _result(facilities.overdue_report(store, today=_today(args)))
    if command == "spend":
        return _result(facilities.spend_report(
            store, from_on=args.from_on, to_on=args.to_on))
    if command == "metrics":
        return _result(facilities.facility_metrics(store))
    if command == "health":
        return _result(facilities.facility_health(store, today=_today(args)))
    raise unknown_command("facility", command)


def handle_facility_command(args: argparse.Namespace) -> Result:
    """Dispatch a ``facility`` invocation."""
    with migrated_store(args) as store:
        return _handle_facility(store, args)
