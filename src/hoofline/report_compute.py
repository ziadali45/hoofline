"""Dispatch one report kind to its analytics; summary bundles headlines."""

from __future__ import annotations

from hoofline.report_ageing import ageing
from hoofline.report_analytics import lessons, occupancy, revenue
from hoofline.report_common import group_by, kind_of, period, row
from hoofline.report_ops import feed_cost, health_compliance, staff_hours
from hoofline.store import Store


def compute(
    store: Store,
    *,
    kind: str,
    period_start: str,
    period_end: str,
    as_of: str,
    params: dict[str, object] | None = None,
) -> dict[str, object]:
    """Run one kind live; ``summary`` aggregates every headline KPI."""
    clean_kind = kind_of(kind)
    period(period_start, period_end)
    if clean_kind == "summary":
        return _summary(store, period_start, period_end, as_of, params)
    if clean_kind == "ageing":
        return ageing(
            store, period_start=period_start, period_end=period_end, as_of=as_of, params=params
        )
    if clean_kind == "health":
        return health_compliance(
            store, period_start=period_start, period_end=period_end, as_of=as_of, params=params
        )
    functions = {
        "occupancy": occupancy,
        "revenue": revenue,
        "lessons": lessons,
        "feed_cost": feed_cost,
        "staff": staff_hours,
    }
    return functions[clean_kind](
        store, period_start=period_start, period_end=period_end, params=params
    )


def _summary(
    store: Store, start: str, end: str, as_of: str, params: dict[str, object] | None
) -> dict[str, object]:
    group_by(params, ("none",))
    parts = [
        compute(store, kind=kind, period_start=start, period_end=end, as_of=as_of)
        for kind in ("occupancy", "revenue", "ageing", "lessons", "feed_cost", "health", "staff")
    ]
    rows: list[dict[str, object]] = []
    kpis: list[dict[str, object]] = []
    for part in parts:
        part_kpis = part["kpis"]
        if not isinstance(part_kpis, list):
            raise TypeError("part_kpis must be a list")
        kpis.extend(part_kpis)
        headline = part_kpis[0]
        rows.append(
            row(
                str(part["kind"]),
                str(part["kind"]),
                amount_cents=int(str(part["total_cents"])),
                numerator=int(str(headline["numerator"])),
                denominator=int(str(headline["denominator"])),
                detail={
                    "metric": headline["metric"],
                    "value_bp": headline["value_bp"],
                    "value_cents": headline["value_cents"],
                    "unit": headline["unit"],
                },
            )
        )
    revenue_total = int(str(parts[1]["total_cents"]))
    return {
        "kind": "summary",
        "period_start": start,
        "period_end": end,
        "as_of": as_of,
        "rows": rows,
        "kpis": kpis,
        "total_cents": revenue_total,
    }
