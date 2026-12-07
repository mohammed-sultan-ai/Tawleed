"""Deterministic parent selection for minimum/maximum child-record rules.

This module uses only the Python standard library so its planning logic can be
unit-tested without the SQL parser or Streamlit runtime.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable


class RelationshipCountPlanner:
    def __init__(self, rules: list[dict[str, Any]] | None = None) -> None:
        self.rules = [dict(rule) for rule in (rules or [])]
        self._counts: dict[tuple[str, str, tuple[str, str]], int] = defaultdict(int)

    @staticmethod
    def _value_key(value: Any) -> tuple[str, str]:
        return type(value).__name__, repr(value)

    def _matching(self, child_table: str, fk_column: str, parent_table: str) -> list[dict[str, Any]]:
        return [
            rule for rule in self.rules
            if rule.get("child_table") == child_table
            and rule.get("via_fk") == fk_column
            and rule.get("parent_table") == parent_table
        ]

    def count_for(self, child_table: str, fk_column: str, parent_value: Any) -> int:
        return self._counts[(child_table, fk_column, self._value_key(parent_value))]

    def limits_for(self, child_table: str, fk_column: str, parent_table: str) -> tuple[int | None, int | None]:
        matching = self._matching(child_table, fk_column, parent_table)
        minimums = [int(rule["minimum"]) for rule in matching if rule.get("minimum") is not None]
        maximums = [int(rule["maximum"]) for rule in matching if rule.get("maximum") is not None]
        return (max(minimums) if minimums else None, min(maximums) if maximums else None)

    def has_maximum(self, child_table: str, fk_column: str, parent_table: str) -> bool:
        return self.limits_for(child_table, fk_column, parent_table)[1] is not None

    def choose_parent(
        self,
        *,
        child_table: str,
        fk_column: str,
        parent_table: str,
        referenced_column: str,
        pool: list[dict[str, Any]],
        choose_index: Callable[[int], int],
    ) -> dict[str, Any] | None:
        if not pool:
            return None
        minimum, maximum = self.limits_for(child_table, fk_column, parent_table)
        eligible = [
            parent for parent in pool
            if maximum is None
            or self.count_for(child_table, fk_column, parent.get(referenced_column)) < maximum
        ]
        if not eligible:
            return None

        if minimum is not None:
            underfilled = [
                parent for parent in eligible
                if self.count_for(child_table, fk_column, parent.get(referenced_column)) < minimum
            ]
            if underfilled:
                lowest_count = min(
                    self.count_for(child_table, fk_column, parent.get(referenced_column))
                    for parent in underfilled
                )
                eligible = [
                    parent for parent in underfilled
                    if self.count_for(child_table, fk_column, parent.get(referenced_column)) == lowest_count
                ]

        return eligible[choose_index(len(eligible))]

    def record_child_row(self, child_table: str, row: dict[str, Any]) -> None:
        # Count each relationship edge once even when both min and max rules
        # are configured for the same child FK.
        seen: set[tuple[str, str, str]] = set()
        for rule in self.rules:
            if rule.get("child_table") != child_table:
                continue
            fk_column = rule.get("via_fk", "")
            parent_table = rule.get("parent_table", "")
            if not fk_column or not parent_table or fk_column in seen:
                continue
            seen.add(fk_column)
            parent_value = row.get(fk_column)
            if parent_value is not None:
                self._counts[(child_table, fk_column, self._value_key(parent_value))] += 1

    def expected_minimum_records(self, child_table: str, fk_column: str, parent_table: str, parent_count: int) -> int:
        minimum, _ = self.limits_for(child_table, fk_column, parent_table)
        return (minimum or 0) * parent_count

    def expected_maximum_records(self, child_table: str, fk_column: str, parent_table: str, parent_count: int) -> int | None:
        _, maximum = self.limits_for(child_table, fk_column, parent_table)
        return maximum * parent_count if maximum is not None else None
