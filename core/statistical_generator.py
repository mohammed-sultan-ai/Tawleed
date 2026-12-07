"""Seeded NumPy-based statistical generation helpers."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Iterable, Sequence

import numpy as np


class StatisticalGenerator:
    """Small wrapper around ``numpy.random.Generator`` for reproducible values."""

    def __init__(self, seed: int | None = None) -> None:
        self.seed = seed
        self.rng = np.random.default_rng(seed)

    def integer(self, low: int, high: int) -> int:
        if high < low:
            low, high = high, low
        return int(self.rng.integers(low, high + 1))

    def decimal(self, low: float, high: float, decimals: int = 2) -> float:
        if high < low:
            low, high = high, low
        return round(float(self.rng.uniform(low, high)), decimals)

    def normal_integer(self, mean: float, sigma: float, low: int, high: int) -> int:
        value = int(round(float(self.rng.normal(mean, sigma))))
        return max(low, min(high, value))

    def weighted(self, choices: Sequence[str], weights: Sequence[float] | None = None) -> str:
        values = list(choices)
        if not values:
            return ""
        probs = None
        if weights is not None:
            arr = np.asarray(weights, dtype=float)
            total = arr.sum()
            if total > 0:
                probs = arr / total
        return str(self.rng.choice(values, p=probs))

    def boolean(self, true_probability: float = 0.5) -> bool:
        return bool(self.rng.random() < true_probability)

    def boundary(self, low: int | float, high: int | float) -> int | float:
        return low if self.boolean() else high

    def date_between(self, start: date, end: date) -> date:
        if end < start:
            start, end = end, start
        days = (end - start).days
        return start + timedelta(days=self.integer(0, days))

    def datetime_between(self, start: datetime, end: datetime) -> datetime:
        if end < start:
            start, end = end, start
        seconds = int((end - start).total_seconds())
        return start + timedelta(seconds=self.integer(0, seconds))

    def random_time(self) -> time:
        return time(hour=self.integer(0, 23), minute=self.integer(0, 59), second=self.integer(0, 59))

    def sample(self, pool: Iterable[str], count: int = 1) -> list[str]:
        values = list(pool)
        if not values:
            return []
        size = min(count, len(values))
        return [str(v) for v in self.rng.choice(values, size=size, replace=size > len(values))]
