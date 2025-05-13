"""Shared competition test fixtures: eligible horses, open shows."""

from __future__ import annotations

from conftest import make_horse, make_owner
from hoofline import competition
from hoofline import health_records as health
from hoofline.horse_records import set_passport
from hoofline.store import Store

STARTS, ENDS, CLOSE = "2027-05-10", "2027-05-11", "2027-05-01"


def make_competition(store: Store, **over: object) -> dict[str, object]:
    args: dict[str, object] = {
        "actor": "jo",
        "name": "Spring Show",
        "venue": "Main Arena",
        "starts_on": STARTS,
        "ends_on": ENDS,
        "entries_close_on": CLOSE,
    }
    args.update(over)
    return competition.create_competition(store, **args)  # type: ignore[arg-type]


def eligible_horse(
    store: Store,
    name: str = "Amber",
    *,
    passport_expires: str | None = "2028-01-01",
    vacc_last_on: str | None = "2026-06-01",
) -> dict[str, object]:
    """A resident horse with passport/vaccination unless opted out."""
    horse = make_horse(store, name)
    if passport_expires is not None:
        set_passport(
            store,
            str(horse["ref"]),
            actor="jo",
            number=f"GB-{horse['id']}",
            issuer="BEF",
            issued_on="2024-01-01",
            expires_on=passport_expires,
            microchip=f"9810200312345{int(str(horse['id'])):02d}",
        )
    if vacc_last_on is not None:
        health.set_vacc_programme(
            store,
            actor="jo",
            horse_id=int(str(horse["id"])),
            vaccine="flu",
            interval_days=365,
            last_on=vacc_last_on,
        )
    return horse


def open_show(store: Store, *, fee_cents: int = 2500, max_entries: int = 2) -> dict[str, str]:
    """Open competition with one DRESSAGE class; returns refs."""
    comp = make_competition(store)
    competition.add_class(
        store,
        actor="jo",
        competition_ref=str(comp["ref"]),
        code="DRESSAGE",
        name="Novice dressage",
        entry_fee_cents=fee_cents,
        max_entries=max_entries,
    )
    competition.transition_competition(store, actor="jo", ref=str(comp["ref"]), target="open")
    owner = make_owner(store)
    return {"competition": str(comp["ref"]), "owner": str(owner["ref"]), "class": "DRESSAGE"}


def enter(
    store: Store,
    setup: dict[str, str],
    horse: dict[str, object],
    *,
    rider: str = "Sam Reed",
    today: str = "2027-04-15",
    owner_ref: str | None = None,
) -> dict[str, object]:
    return competition.add_entry(
        store,
        actor="jo",
        competition_ref=setup["competition"],
        class_code=setup["class"],
        horse_ref=str(horse["ref"]),
        rider_name=rider,
        owner_ref=owner_ref or setup["owner"],
        today=today,
    )
