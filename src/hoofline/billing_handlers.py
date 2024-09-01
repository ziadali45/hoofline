"""Billing CLI handlers: argparse namespace in, payload dict out.

Text rendering reuses the yard ``render_payload`` so ``--json``
and text mirror the same fields. Line specs for manual invoices
are ``CODE:QTY_X100:UNIT_CENTS:TAX_BP:DISCOUNT_BP:DESCRIPTION``;
malformed specs raise ValidationError naming the spec, never a
silent skip or default.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from hoofline import billing
from hoofline.errors import HooflineError, ValidationError
from hoofline.records import Page
from hoofline.store import Store
from hoofline.yard_cli import render_payload

Result = tuple[dict[str, object], str, int]
Handler = Callable[[Store, argparse.Namespace], dict[str, object]]


def _page(args: argparse.Namespace) -> Page:
    return Page(limit=args.limit, offset=args.offset)


def parse_line_spec(spec: str) -> billing.LineInput:
    """Parse one ``--line`` spec; every field is explicit."""
    parts = spec.split(":", 5)
    if len(parts) != 6:
        raise ValidationError(
            "line spec must be CODE:QTY_X100:UNIT_CENTS:TAX_BP:DISCOUNT_BP:DESCRIPTION",
            detail=spec,
        )
    code, qty, unit, tax, discount, description = parts
    try:
        numbers = [int(value) for value in (qty, unit, tax, discount)]
    except ValueError:
        raise ValidationError("line spec numbers must be integers", detail=spec) from None
    return billing.LineInput(
        code=code, description=description, qty_x100=numbers[0],
        unit_cents=numbers[1], tax_bp=numbers[2], discount_bp=numbers[3],
    )


def _price_set(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.set_price(
        store, actor=args.actor, code=args.code, description=args.description,
        unit_cents=args.unit_cents, tax_bp=args.tax_bp,
        effective_from=args.effective_from,
    )


def _price_list(store: Store, args: argparse.Namespace) -> dict[str, object]:
    active = None if args.active is None else args.active == "true"
    return billing.list_prices(
        store, page=_page(args), sort=args.sort, code=args.code, active=active
    )


def _price_show(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.get_price(store, args.code, on_date=args.on)


def _price_deactivate(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.deactivate_price(
        store, actor=args.actor, code=args.code, effective_from=args.effective_from
    )


def _invoice_generate(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.generate_invoice(
        store, actor=args.actor, owner_id=args.owner_id,
        period_start=args.period_start, period_end=args.period_end,
        monthly_cents=args.monthly_cents, price_code=args.price_code,
        contract_id=args.contract_id, tax_bp=args.tax_bp, code=args.code,
        terms_days=args.terms_days,
    )


def _invoice_create(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.create_invoice(
        store, actor=args.actor, owner_id=args.owner_id,
        period_start=args.period_start, period_end=args.period_end,
        lines=[parse_line_spec(spec) for spec in args.line],
        contract_id=args.contract_id, terms_days=args.terms_days,
    )


def _invoice_show(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.get_invoice(store, args.ref)


def _invoice_list(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.list_invoices(
        store, page=_page(args), sort=args.sort, owner_id=args.owner_id,
        contract_id=args.contract_id, status=args.status, kind=args.kind,
    )


def _invoice_issue(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.issue_invoice(
        store, actor=args.actor, invoice_ref=args.ref,
        issued_on=args.issued_on, terms_days=args.terms_days,
    )


def _invoice_void(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.void_invoice(
        store, actor=args.actor, invoice_ref=args.ref,
        reason=args.reason, voided_on=args.voided_on,
    )


def _invoice_add_line(store: Store, args: argparse.Namespace) -> dict[str, object]:
    line = billing.LineInput(
        code=args.code, description=args.description, qty_x100=args.qty_x100,
        unit_cents=args.unit_cents, tax_bp=args.tax_bp,
        discount_bp=args.discount_bp, contract_id=args.contract_id,
    )
    return billing.add_line(store, actor=args.actor, invoice_ref=args.ref, line=line)


def _invoice_add_price_line(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.add_price_line(
        store, actor=args.actor, invoice_ref=args.ref, code=args.code,
        qty_x100=args.qty_x100, on_date=args.on, discount_bp=args.discount_bp,
        description=args.description,
    )


def _payment_record(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.record_payment(
        store, actor=args.actor, invoice_ref=args.invoice_ref,
        amount_cents=args.amount_cents, method=args.method,
        received_on=args.received_on, to_credit=args.to_credit,
    )


def _payment_show(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.get_payment(store, args.ref)


def _payment_list(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.list_payments(
        store, page=_page(args), sort=args.sort, invoice_ref=args.invoice_ref,
        status=args.status, method=args.method,
    )


def _payment_clear(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.clear_payment(
        store, actor=args.actor, payment_ref=args.ref, cleared_on=args.cleared_on
    )


def _payment_bounce(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.bounce_payment(
        store, actor=args.actor, payment_ref=args.ref,
        bounced_on=args.bounced_on, reason=args.reason,
    )


def _credit_issue(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.issue_credit(
        store, actor=args.actor, owner_id=args.owner_id,
        amount_cents=args.amount_cents, reason=args.reason,
        issued_on=args.issued_on, invoice_ref=args.invoice_ref,
    )


def _credit_apply(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.apply_credit(
        store, actor=args.actor, credit_ref=args.credit_ref,
        invoice_ref=args.invoice_ref, amount_cents=args.amount_cents,
        applied_on=args.applied_on,
    )


def _credit_show(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.get_credit(store, args.ref)


def _credit_list(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.list_credits(
        store, page=_page(args), sort=args.sort,
        owner_id=args.owner_id, status=args.status,
    )


def _billing_statement(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.statement(store, owner_id=args.owner_id)


def _billing_sweep(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.overdue_sweep(store, actor=args.actor, as_of=args.as_of)


def _billing_late_fees(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.generate_late_fees(
        store, actor=args.actor, as_of=args.as_of, bp=args.bp,
        cap_cents=args.cap_cents, terms_days=args.terms_days,
    )


def _billing_metrics(store: Store, _args: argparse.Namespace) -> dict[str, object]:
    return billing.billing_metrics(store)


def _setting_set(store: Store, args: argparse.Namespace) -> dict[str, object]:
    return billing.set_billing_setting(
        store, actor=args.actor, key=args.key, value=args.value
    )


def _setting_show(store: Store, _args: argparse.Namespace) -> dict[str, object]:
    return billing.billing_settings(store)


_HANDLERS: dict[str, Handler] = {
    "price.set": _price_set,
    "price.list": _price_list,
    "price.show": _price_show,
    "price.deactivate": _price_deactivate,
    "invoice.generate": _invoice_generate,
    "invoice.create": _invoice_create,
    "invoice.show": _invoice_show,
    "invoice.list": _invoice_list,
    "invoice.issue": _invoice_issue,
    "invoice.void": _invoice_void,
    "invoice.add-line": _invoice_add_line,
    "invoice.add-price-line": _invoice_add_price_line,
    "payment.record": _payment_record,
    "payment.show": _payment_show,
    "payment.list": _payment_list,
    "payment.clear": _payment_clear,
    "payment.bounce": _payment_bounce,
    "credit.issue": _credit_issue,
    "credit.apply": _credit_apply,
    "credit.show": _credit_show,
    "credit.list": _credit_list,
    "billing.statement": _billing_statement,
    "billing.overdue-sweep": _billing_sweep,
    "billing.late-fees": _billing_late_fees,
    "billing.metrics": _billing_metrics,
    "billing.setting.set": _setting_set,
    "billing.setting.show": _setting_show,
}


def _command_key(args: argparse.Namespace) -> str:
    if args.command == "billing" and getattr(args, "billing_command", None) == "setting":
        return f"billing.setting.{args.setting_command}"
    sub = getattr(args, f"{args.command}_command", None)
    return f"{args.command}.{sub}"


def run_billing_command(store: Store, args: argparse.Namespace) -> Result:
    """Execute one billing command; returns payload, text, exit code."""
    handler = _HANDLERS.get(_command_key(args))
    if handler is None:  # argparse restricts choices; guards future edits
        raise HooflineError(f"unknown billing command: {_command_key(args)}")
    payload = handler(store, args)
    return payload, render_payload(payload), 0
