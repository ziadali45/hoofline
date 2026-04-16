"""Shared portability fixtures: seeded yard, bundle and CSV files."""

from __future__ import annotations

import json
from pathlib import Path

from tests.conftest import make_horse, make_owner

from hoofline import portability
from hoofline.schema import apply_migrations
from hoofline.store import Store


def seeded(store: Store) -> dict[str, str]:
    """Two owners (one business) and two horses with known refs."""
    sam = make_owner(store, "Sam Reed", email="sam@example.com", phone="+441234567890")
    acme = make_owner(
        store,
        "Acme Livery",
        kind="business",
        legal_name="Acme Livery Ltd",
        email="office@acme.example",
    )
    amber = make_horse(store, "Amber")
    bramble = make_horse(
        store,
        "Bramble",
        breed="Cob",
        sex="gelding",
        colour="black",
        height_cm=145,
        status="expected",
    )
    return {
        "sam": str(sam["ref"]),
        "acme": str(acme["ref"]),
        "amber": str(amber["ref"]),
        "bramble": str(bramble["ref"]),
    }


def fresh_store(path: Path) -> Store:
    store = Store(path).open()
    apply_migrations(store)
    return store


def export_yard(store: Store, path: Path) -> dict:
    return portability.export_bundle(
        store, actor="jo", kind="yard", out_path=path, at="2027-01-01T09:00:00Z"
    )


def tamper(path: Path, mutate: object) -> None:
    """Rewrite a bundle JSON file after applying ``mutate``."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    mutate(payload)  # type: ignore[operator]
    path.write_text(json.dumps(payload), encoding="utf-8")


OWNERS_CSV = (
    "ref,kind,display_name,legal_name,email,phone,status\n"
    ",person,Pat Lane,,pat@example.com,+441111111111,active\n"
    "OWN-ABC123,business,Stable Co,Stable Co Ltd,,,prospect\n"
)
HORSES_CSV = (
    "ref,name,breed,sex,birth_date,colour,height_cm,status\n"
    ",Clover,Welsh,mare,2019-03-02,grey,138,resident\n"
    "HRS-XYZ789,Duke,Shire,gelding,2018-06-01,bay,175,expected\n"
)


def write_csv(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def count_rows(store: Store, table: str) -> int:
    row = store.query_one(f"SELECT COUNT(*) AS n FROM {table}")
    return int(str(row["n"])) if row else 0
