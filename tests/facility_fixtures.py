"""Shared facility test fixtures: assets, contractors, work."""

from __future__ import annotations

from hoofline import facilities
from hoofline.store import Store


def make_asset(store: Store, **over: object) -> dict[str, object]:
    """A good fencing asset installed 2024-01-15, 180-day cycle."""
    args: dict[str, object] = {
        "actor": "jo",
        "kind": "fencing",
        "name": "North fence",
        "location": "Top field",
        "condition": "good",
        "installed_on": "2024-01-15",
        "purchase_cents": 500_000,
        "replacement_cents": 700_000,
        "inspection_interval_days": 180,
    }
    args.update(over)
    return facilities.add_asset(store, **args)  # type: ignore[arg-type]


def make_contractor(store: Store, **over: object) -> dict[str, object]:
    """An insured fencing contractor at $85.00/hour."""
    args: dict[str, object] = {
        "actor": "jo",
        "name": "Fence Co",
        "trade": "fencing",
        "email": "crew@fence.example.com",
        "phone": "+15551234567",
        "hourly_cents": 8500,
        "insurance_expires_on": "2027-12-31",
        "license_no": "LIC-1",
    }
    args.update(over)
    return facilities.add_contractor(store, **args)  # type: ignore[arg-type]


def make_work(store: Store, asset_ref: str, **over: object) -> dict[str, object]:
    """An open normal work order due 2026-02-01, estimate $400."""
    args: dict[str, object] = {
        "actor": "jo",
        "asset_ref": asset_ref,
        "title": "Replace rails",
        "description": None,
        "priority": "normal",
        "due_on": "2026-02-01",
        "estimated_cents": 40_000,
    }
    args.update(over)
    return facilities.add_work_order(store, **args)  # type: ignore[arg-type]


def facility_setup(store: Store) -> dict[str, str]:
    """One asset, one contractor, one open work order."""
    asset = make_asset(store)
    contractor = make_contractor(store)
    work = make_work(store, str(asset["ref"]))
    return {
        "asset": str(asset["ref"]),
        "contractor": str(contractor["ref"]),
        "work": str(work["ref"]),
    }


def assign_work(
    store: Store,
    refs: dict[str, str],
    *,
    contractor_ref: str | None = None,
    scheduled_on: str = "2026-01-20",
) -> dict[str, object]:
    """Assign the setup work order, defaulting to its contractor."""
    return facilities.assign_work_order(
        store,
        actor="jo",
        ref=refs["work"],
        contractor_ref=contractor_ref or refs["contractor"],
        scheduled_on=scheduled_on,
    )


def record_cost(store: Store, refs: dict[str, str], **over: object) -> dict[str, object]:
    """Record the standard materials cost against the setup work."""
    args: dict[str, object] = {
        "actor": "jo",
        "asset_ref": refs["asset"],
        "work_ref": refs["work"],
        "contractor_ref": None,
        "kind": "materials",
        "amount_cents": 12_500,
        "incurred_on": "2026-01-21",
        "description": "rails and posts",
        "invoice_ref": "INV-9",
    }
    args.update(over)
    return facilities.add_cost(store, **args)  # type: ignore[arg-type]
