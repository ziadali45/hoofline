"""Facility contractors: create, show, list, lifecycle moves.

A contractor carries a trade, an hourly USD-cent rate, and an
insurance expiry; assignment to a work order refuses suspended
or archived contractors and insurance that does not cover the
scheduled day (see ``facility_common.check_contractor_assignable``).
Archiving is refused while live work is still assigned.
See ``docs/facilities.md``.
"""

from __future__ import annotations

from hoofline.facility_common import meta


def contractor_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "id": int(str(row["id"])), "ref": str(row["ref"]), "name": str(row["name"]),
        "trade": str(row["trade"]), "email": row["email"], "phone": row["phone"],
        "status": str(row["status"]), "hourly_cents": int(str(row["hourly_cents"])),
        "insurance_expires_on": row["insurance_expires_on"],
        "license_no": row["license_no"], **meta(row),
    }
