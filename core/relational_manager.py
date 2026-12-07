"""Relational consistency helpers and a local CHECK-expression evaluator."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable

import sqlglot
from sqlglot import exp

from .schema_models import DatabaseSchema, GenerationConfig, TableSchema
from .relationship_count_planner import RelationshipCountPlanner
from .statistical_generator import StatisticalGenerator


def _value(node: Any, row: dict[str, Any]) -> Any:
    """Recursively evaluate a SQLGlot expression against a generated row.

    Returns ``None`` when the expression is outside the supported local subset,
    which means "unknown" rather than "false" for CHECK purposes.
    """
    if node is None:
        return None
    if isinstance(node, exp.Paren):
        return _value(node.this, row)
    if isinstance(node, exp.Literal):
        if node.args.get("is_string"):
            return node.this
        try:
            return float(node.this) if "." in str(node.this) else int(node.this)
        except (TypeError, ValueError):
            return node.this
    if isinstance(node, exp.Boolean):
        return bool(node.this)
    if isinstance(node, exp.Null):
        return None
    if isinstance(node, exp.Column):
        return row.get(node.name)
    if isinstance(node, exp.Tuple):
        return [_value(item, row) for item in node.expressions]
    if isinstance(node, exp.Cast):
        return _value(node.this, row)
    if isinstance(node, exp.Neg):
        inner = _value(node.this, row)
        return -inner if isinstance(inner, (int, float)) else None
    if isinstance(node, exp.Not):
        inner = _value(node.this, row)
        return None if inner is None else not inner
    if isinstance(node, exp.And):
        left, right = _value(node.this, row), _value(node.expression, row)
        if left is None or right is None:
            return None if False not in (left, right) else False
        return bool(left and right)
    if isinstance(node, exp.Or):
        left, right = _value(node.this, row), _value(node.expression, row)
        if left is None or right is None:
            return True if True in (left, right) else None
        return bool(left or right)
    if isinstance(node, exp.Is):
        target = _value(node.this, row)
        is_null = isinstance(node.expression, exp.Null)
        return None if not is_null else target is None
    if isinstance(node, exp.Between):
        target, low, high = _value(node.this, row), _value(node.args.get("low"), row), _value(node.args.get("high"), row)
        if None in (target, low, high):
            return None
        try:
            return low <= target <= high
        except TypeError:
            return None
    if isinstance(node, exp.In):
        target = _value(node.this, row)
        candidates = node.args.get("expressions") or []
        values = [_value(item, row) for item in candidates]
        if target is None or any(v is None for v in values):
            return None
        return target in values
    if isinstance(node, (exp.GT, exp.GTE, exp.LT, exp.LTE, exp.EQ, exp.NEQ)):
        left, right = _value(node.this, row), _value(node.expression, row)
        if left is None or right is None:
            return None
        try:
            if isinstance(node, exp.GT):
                return left > right
            if isinstance(node, exp.GTE):
                return left >= right
            if isinstance(node, exp.LT):
                return left < right
            if isinstance(node, exp.LTE):
                return left <= right
            if isinstance(node, exp.EQ):
                return left == right
            return left != right
        except TypeError:
            return None
    if isinstance(node, (exp.Add, exp.Sub, exp.Mul, exp.Div)):
        left, right = _value(node.this, row), _value(node.expression, row)
        if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
            return None
        try:
            if isinstance(node, exp.Add):
                return left + right
            if isinstance(node, exp.Sub):
                return left - right
            if isinstance(node, exp.Mul):
                return left * right
            return left / right if right != 0 else None
        except (TypeError, ZeroDivisionError):
            return None
    if isinstance(node, exp.Func):
        sql_name = node.sql_name().upper() if hasattr(node, "sql_name") else ""
        if sql_name == "LENGTH":
            target = _value(node.this, row)
            return len(str(target)) if target is not None else None
        if sql_name in ("ABS", "ROUND"):
            target = _value(node.this, row)
            if isinstance(target, (int, float)):
                return abs(target) if sql_name == "ABS" else round(target)
            return None
        if sql_name == "LOWER":
            target = _value(node.this, row)
            return str(target).lower() if target is not None else None
        return None
    return None


class CheckEvaluator:
    """Evaluates the supported subset of CHECK expressions locally."""

    def __init__(self, expressions: Iterable[str]) -> None:
        self.expressions = list(expressions)
        self.parsed: list[Any] = []
        self.unsupported: list[str] = []
        for expression in self.expressions:
            try:
                self.parsed.append(sqlglot.parse_one(expression, read="sqlite"))
            except Exception:
                self.unsupported.append(expression)

    def evaluate(self, row: dict[str, Any]) -> bool | None:
        result: bool | None = None
        for node in self.parsed:
            outcome = _value(node, row)
            if outcome is False:
                return False
            if outcome is None:
                result = None
        return result


def _as_same_type(reference: Any, value: Any) -> Any:
    if isinstance(reference, datetime):
        if isinstance(value, date) and not isinstance(value, datetime):
            return datetime(value.year, value.month, value.day)
        return value
    if isinstance(reference, date):
        return value.date() if isinstance(value, datetime) else value
    if isinstance(reference, str):
        return value.isoformat() if isinstance(value, (date, datetime)) else str(value)
    return value


class RelationalManager:
    """Chooses real parent keys and applies configurable business rules."""

    def __init__(self, config: GenerationConfig, stats: StatisticalGenerator) -> None:
        self.config = config
        self.stats = stats
        self.rules = config.business_rules or {}
        self.relationship_planner = RelationshipCountPlanner(self.rules.get("relationship_counts", []))

    def choose_parent(self, table: TableSchema, fk: Any, pools: dict[str, list[dict[str, Any]]], fk_column: str) -> dict[str, Any] | None:
        pool = pools.get(fk.referenced_table) or []
        referenced_column = (fk.referenced_column or "").strip()
        if not referenced_column:
            return None

        # A nullable UNIQUE parent key may legitimately contain NULL. NULL
        # does not identify a parent row, so it must never be substituted with
        # another column's value (such as the parent's primary key).
        pool = [parent for parent in pool if parent.get(referenced_column) is not None]
        if not pool:
            return None

        return self.relationship_planner.choose_parent(
            child_table=table.name,
            fk_column=fk_column,
            parent_table=fk.referenced_table,
            referenced_column=referenced_column,
            pool=pool,
            choose_index=lambda length: self.stats.integer(0, length - 1),
        )

    def record_child_row(self, table_name: str, row: dict[str, Any]) -> None:
        self.relationship_planner.record_child_row(table_name, row)

    def has_maximum_related_records(self, table_name: str, fk_column: str, parent_table: str) -> bool:
        return self.relationship_planner.has_maximum(table_name, fk_column, parent_table)

    def relationship_minimum_records(
        self, table_name: str, fk_column: str, parent_table: str, parent_count: int
    ) -> int:
        return self.relationship_planner.expected_minimum_records(table_name, fk_column, parent_table, parent_count)

    def relationship_maximum_records(
        self, table_name: str, fk_column: str, parent_table: str, parent_count: int
    ) -> int | None:
        return self.relationship_planner.expected_maximum_records(table_name, fk_column, parent_table, parent_count)

    def apply_rules(
        self,
        table_name: str,
        row: dict[str, Any],
        parent_rows: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        for rule in self.rules.get("date_follows_parent", []):
            if rule.get("table") != table_name:
                continue
            column = rule.get("column")
            if not column or column not in row:
                continue
            base: Any = None
            if rule.get("via_fk") and rule.get("parent_column"):
                parent = parent_rows.get(rule["via_fk"])
                if parent:
                    base = parent.get(rule["parent_column"])
            elif rule.get("self_column"):
                base = row.get(rule["self_column"])
            if base is None:
                continue
            low, high = rule.get("offset_days", (0, 30))
            offset = timedelta(days=self.stats.integer(int(low), int(high)))
            reference = row.get(column)
            if isinstance(base, datetime):
                row[column] = base + offset if isinstance(reference, datetime) else (base + offset).date()
            elif isinstance(base, date):
                shifted = base + offset
                row[column] = shifted if isinstance(reference, date) else shifted.isoformat()
            else:
                row[column] = str(base)
            row[column] = _as_same_type(reference, row[column])

        # Rules where a child/self date must not exceed its reference date.
        # The reference can be another column in the same row or a column in a parent row.
        for rule in self.rules.get("date_before_parent", []):
            if rule.get("table") != table_name:
                continue
            column = rule.get("column")
            if not column or column not in row:
                continue
            base: Any = None
            if rule.get("via_fk") and rule.get("parent_column"):
                parent = parent_rows.get(rule["via_fk"])
                if parent:
                    base = parent.get(rule["parent_column"])
            elif rule.get("self_column"):
                base = row.get(rule["self_column"])
            if base is None:
                continue
            low, high = rule.get("offset_days", (0, 30))
            offset = timedelta(days=self.stats.integer(int(low), int(high)))
            reference = row.get(column)
            if isinstance(base, datetime):
                shifted = base - offset
                row[column] = shifted if isinstance(reference, datetime) else shifted.date()
            elif isinstance(base, date):
                shifted = base - offset
                row[column] = shifted if isinstance(reference, date) else shifted.isoformat()
            else:
                # If date parsing is unavailable, using the same value is safe for <=.
                row[column] = str(base)
            row[column] = _as_same_type(reference, row[column])

        for rule in self.rules.get("copy_from_parent", []):
            if rule.get("table") != table_name:
                continue
            column = rule.get("column")
            if not column or column not in row:
                continue
            if rule.get("self_column"):
                value = row.get(rule["self_column"])
            else:
                parent = parent_rows.get(rule.get("via_fk", ""))
                if not parent:
                    continue
                value = parent.get(rule.get("parent_column", ""))
            if value is not None:
                row[column] = value
        return row
