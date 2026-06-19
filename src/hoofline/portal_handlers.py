"""Dispatch for ``portal`` CLI commands."""

from __future__ import annotations

import argparse

from hoofline import cli_common, portal
from hoofline.errors import ValidationError
from hoofline.store import Store

Result = cli_common.Result
_page, _result = cli_common.page_of, cli_common.result


def _handle_token(store: Store, args: argparse.Namespace) -> Result:
    command = args.token_command
    if command == "issue":
        return _result(
            portal.issue_token(
                store,
                actor=args.actor,
                owner_ref=args.owner,
                label=args.label,
                scopes=args.scopes,
                ttl_days=args.ttl_days,
                at=args.at,
            )
        )
    if command == "list":
        return _result(
            portal.list_tokens(
                store,
                page=_page(args),
                sort=args.sort,
                owner_ref=args.owner,
                status=args.status,
                scope=args.scope,
            )
        )
    if command == "show":
        return _result(portal.get_token(store, args.ref))
    if command == "revoke":
        return _result(
            portal.revoke_token(
                store, actor=args.actor, ref=args.ref, reason=args.reason, at=args.at
            )
        )
    if command == "rotate":
        return _result(
            portal.rotate_token(
                store, actor=args.actor, ref=args.ref, ttl_days=args.ttl_days, at=args.at
            )
        )
    if command == "expire":
        return _result(portal.expire_tokens(store, actor=args.actor, at=args.at))
    if command == "auth":
        return _result(portal.authenticate(store, args.token, scope=args.scope, at=args.at))
    raise ValidationError(f"unknown token command: {command}")


def _handle_request(store: Store, args: argparse.Namespace) -> Result:
    command = args.request_command
    if command == "create":
        return _result(
            portal.create_request(
                store,
                args.token,
                kind=args.kind,
                subject=args.subject,
                body=args.body,
                horse_ref=args.horse,
                amount_cents=args.amount_cents,
                at=args.at,
            )
        )
    if command == "list":
        return _result(
            portal.list_requests(
                store,
                page=_page(args),
                sort=args.sort,
                status=args.status,
                kind=args.kind,
                owner_ref=args.owner,
            )
        )
    if command == "mine":
        return _result(
            portal.list_own_requests(
                store, args.token, page=_page(args), sort=args.sort, status=args.status, at=args.at
            )
        )
    if command == "show":
        return _result(portal.get_request(store, args.ref))
    if command == "decide":
        return _result(
            portal.decide_request(
                store,
                actor=args.actor,
                ref=args.ref,
                decision=args.decision,
                note=args.note,
                at=args.at,
            )
        )
    if command == "cancel":
        return _result(
            portal.cancel_request(
                store, actor=args.actor, ref=args.ref, reason=args.reason, at=args.at
            )
        )
    if command == "cancel-own":
        return _result(
            portal.cancel_own_request(
                store, args.token, ref=args.ref, reason=args.reason, at=args.at
            )
        )
    if command == "comment":
        return _result(
            portal.comment_request(
                store, actor=args.actor, ref=args.ref, note=args.note, at=args.at
            )
        )
    if command == "comment-own":
        return _result(
            portal.comment_own_request(store, args.token, ref=args.ref, note=args.note, at=args.at)
        )
    if command == "events":
        return _result(
            portal.list_request_events(store, args.ref, page=_page(args), sort=args.sort)
        )
    raise ValidationError(f"unknown request command: {command}")


def _handle_portal(store: Store, args: argparse.Namespace) -> Result:
    command = args.portal_command
    if command == "token":
        return _handle_token(store, args)
    if command == "request":
        return _handle_request(store, args)
    if command == "view":
        return _result(portal.portal_view(store, args.token, scope=args.scope, at=args.at))
    if command == "access":
        return _result(
            portal.list_access(
                store,
                page=_page(args),
                sort=args.sort,
                result=args.result,
                owner_ref=args.owner,
                action=args.action,
            )
        )
    if command == "metrics":
        return _result(portal.portal_metrics(store, at=args.at))
    raise ValidationError(f"unknown portal command: {command}")


def handle_portal_command(args: argparse.Namespace) -> Result:
    """Dispatch a ``portal`` invocation; migrations apply first."""
    with cli_common.migrated_store(args) as store:
        return _handle_portal(store, args)
