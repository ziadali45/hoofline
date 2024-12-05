"""Payment, credit, and billing-report CLI handlers.

Split from :mod:`hoofline.billing_handlers` (price/invoice
handlers and dispatch) to keep each module small; the dispatch
table there imports these handlers by name.
"""

from __future__ import annotations

import argparse

from hoofline import billing
from hoofline.records import Page
from hoofline.store import Store


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def _payment_record(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.record_payment(
        store,
        actor=args.actor,
        invoice_ref=args.invoice_ref,
        amount_cents=args.amount_cents,
        method=args.method,
        received_on=args.received_on,
        to_credit=args.to_credit,
    )


def _payment_show(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.get_payment(store, args.ref)


def _payment_list(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.list_payments(
        store,
        page=_page(args),
        sort=args.sort,
        invoice_ref=args.invoice_ref,
        status=args.status,
        method=args.method,
    )


def _payment_clear(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.clear_payment(
        store, actor=args.actor, payment_ref=args.ref, cleared_on=args.cleared_on
    )


def _payment_bounce(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.bounce_payment(
        store,
        actor=args.actor,
        payment_ref=args.ref,
        bounced_on=args.bounced_on,
        reason=args.reason,
    )


def _credit_issue(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.issue_credit(
        store,
        actor=args.actor,
        owner_id=args.owner_id,
        amount_cents=args.amount_cents,
        reason=args.reason,
        issued_on=args.issued_on,
        invoice_ref=args.invoice_ref,
    )


def _credit_apply(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.apply_credit(
        store,
        actor=args.actor,
        credit_ref=args.credit_ref,
        invoice_ref=args.invoice_ref,
        amount_cents=args.amount_cents,
        applied_on=args.applied_on,
    )


def _credit_show(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.get_credit(store, args.ref)


def _credit_list(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.list_credits(
        store,
        page=_page(args),
        sort=args.sort,
        owner_id=args.owner_id,
        status=args.status,
    )


def _billing_statement(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.statement(store, owner_id=args.owner_id)


def _billing_sweep(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.overdue_sweep(store, actor=args.actor, as_of=args.as_of)


def _billing_late_fees(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.generate_late_fees(
        store,
        actor=args.actor,
        as_of=args.as_of,
        bp=args.bp,
        cap_cents=args.cap_cents,
        terms_days=args.terms_days,
    )


def _billing_metrics(store: Store, _args: argparse.Namespace) -> dict[str, object]:
    return billing.billing_metrics(store)


def _setting_set(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.set_billing_setting(store, actor=args.actor, key=args.key, value=args.value)


def _setting_show(store: Store, _args: argparse.Namespace) -> dict[str, object]:
    return billing.billing_settings(store)
