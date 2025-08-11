"""Shared helpers for the owner portal (migrations 95-99).

A raw token (``hpt_...``) is shown once at issue/rotation; only its
SHA-256 hash is stored, so a database leak yields no usable token.
Tokens are scoped and expiring, every authentication attempt is
access-logged (allowed or denied, never with the raw token), and
owner self-service writes audit under the owner's own ref as actor.
Money on requests is integer USD cents. See ``docs/portal.md``.
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from dataclasses import dataclass

from hoofline.errors import NotFoundError, PermissionDeniedError, ValidationError
from hoofline.records import check_transition, filtered_page, stamp
from hoofline.records import meta_view as meta
from hoofline.store import Store, domain_audit
from hoofline.validation import require_choice, require_text

__all__ = ["check_transition", "filtered_page", "meta", "stamp"]

SCOPES = ("profile", "horses", "invoices", "contracts", "requests")
TOKEN_STATUSES = ("active", "revoked", "expired")
REQUEST_KINDS = ("contact_update", "horse_care", "visit", "lesson", "contract_change", "other")
REQUEST_STATUSES = ("pending", "approved", "rejected", "cancelled")
REQUEST_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("approved", "rejected", "cancelled"), "approved": (), "rejected": (),
    "cancelled": ()}
TOKEN_PREFIX = "hpt_"
MAX_TTL_DAYS = 365
audit = domain_audit("portal")


@dataclass(frozen=True)
class Principal:
    """An authenticated owner: who the token speaks for, and its scopes."""

    owner_id: int
    owner_ref: str
    token_id: int
    token_ref: str
    scopes: tuple[str, ...]


def hash_token(raw: str) -> str:
    """SHA-256 hex of a raw token; the only form ever stored."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_raw_token() -> str:
    """A fresh raw token; returned to the caller exactly once."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)
