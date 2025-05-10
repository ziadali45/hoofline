"""In-process metrics: thread-safe counters and duration samples.

Extracted from :mod:`hoofline.observability`, which re-exports
:class:`Metrics` for existing callers.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from hoofline.errors import ValidationError
from hoofline.validation import require_text


class Metrics:
    """Thread-safe counters plus named duration samples."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, int] = {}
        self._durations: dict[str, list[float]] = {}

    def increment(self, name: str, amount: int = 1) -> int:
        key = require_text(name, "metric name", max_length=80)
        if isinstance(amount, bool) or not isinstance(amount, int) or amount == 0:
            raise ValidationError("metric amount must be a nonzero integer")
        with self._lock:
            self._counters[key] = self._counters.get(key, 0) + amount
            return self._counters[key]

    def observe_ms(self, name: str, milliseconds: float) -> None:
        key = require_text(name, "metric name", max_length=80)
        if milliseconds < 0:
            raise ValidationError("duration must not be negative")
        with self._lock:
            self._durations.setdefault(key, []).append(float(milliseconds))

    @contextmanager
    def timed(self, name: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.observe_ms(name, (time.perf_counter() - start) * 1000.0)

    def _aggregates(self) -> tuple[dict[str, int], dict[str, dict[str, object]]]:
        with self._lock:
            counters = dict(sorted(self._counters.items()))
            durations: dict[str, dict[str, object]] = {
                name: {
                    "count": len(samples),
                    "total_ms": round(sum(samples), 3),
                    "max_ms": round(max(samples), 3),
                }
                for name, samples in sorted(self._durations.items())
            }
        return counters, durations

    def snapshot(self) -> dict[str, object]:
        counters, durations = self._aggregates()
        return {"counters": counters, "durations": durations}

    def render_text(self) -> str:
        counters, durations = self._aggregates()
        lines = [f"{name} {value}" for name, value in counters.items()]
        lines += [f"{name}_ms_total {stats['total_ms']}" for name, stats in durations.items()]
        return "\n".join(lines)

    def render_prometheus(self) -> str:
        counters, _ = self._aggregates()
        return render_prometheus(counters)


def render_prometheus(counters: Mapping[str, int | float]) -> str:
    """Prometheus text exposition for point-in-time counters.

    Names are prefixed ``hoofline_`` and sanitized to the
    exposition alphabet; every series is a gauge because the
    values are read from the database at export time, not
    accumulated by a long-running process.
    """
    lines: list[str] = []
    for name in sorted(counters):
        metric = "hoofline_" + re.sub(r"[^a-zA-Z0-9_:]", "_", name)
        lines.append(f"# TYPE {metric} gauge")
        lines.append(f"{metric} {counters[name]}")
    return "\n".join(lines) + ("\n" if lines else "")


def flatten_counters(prefix: str, value: object, out: dict[str, int]) -> None:
    """Flatten nested integer counters to ``prefix_key`` names."""
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        out[prefix] = value
    elif isinstance(value, dict):
        for key in sorted(value):
            flatten_counters(f"{prefix}_{key}", value[key], out)
