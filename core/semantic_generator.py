"""Constraint-aware candidate generation and referential auditing.

This module deliberately does not embed healthcare, commerce, finance, HR, or
other business vocabularies. Cross-field meaning belongs in semantic_rules_engine
and must be inferred conservatively or declared explicitly by the schema owner.
"""
from __future__ import annotations

import re
from typing import Any

from .schema_models import ColumnDef, ColumnKind, DatabaseSchema, TableSchema

_LITERAL = re.compile(
    r"\s*('(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|-?\d+(?:\.\d+)?|TRUE|FALSE|NULL)\s*",
    re.IGNORECASE,
)


class SemanticCoherenceEngine:
    """Generate values within declared CHECK constraints; audit FK integrity.

    It intentionally does not infer that a field called ``age`` is current age,
    that an amount includes taxes, that a person's gender controls a name, or
    that a child-table snapshot must equal a mutable parent field. Those are
    semantics, not facts contained in a SQL type declaration.
    """

    def __init__(self, schema: DatabaseSchema, stats: Any, fake: Any, business_rules: dict[str, Any] | None = None) -> None:
        self.schema = schema
        self.stats = stats
        self.fake = fake
        self.business_rules = business_rules or {}
        self._enum_cache: dict[tuple[str, str], tuple[Any, ...]] = {}
        self._bounds_cache: dict[tuple[str, str], tuple[float | None, float | None]] = {}
        self._compile_constraint_hints()

    @staticmethod
    def _parse_enum(expression: str, column_name: str) -> tuple[Any, ...] | None:
        identifier = rf'["`\[]?{re.escape(column_name)}["`\]]?'
        match = re.search(rf"(?is){identifier}\s+IN\s*\(([^()]*)\)", expression)
        if not match:
            return None
        values: list[Any] = []
        for piece in match.group(1).split(","):
            literal = _LITERAL.fullmatch(piece)
            if not literal:
                return None
            token = literal.group(1)
            if token.startswith("'"):
                value: Any = token[1:-1].replace("''", "'")
            elif token.startswith('"'):
                value = token[1:-1].replace('""', '"')
            elif token.upper() == "TRUE":
                value = True
            elif token.upper() == "FALSE":
                value = False
            elif token.upper() == "NULL":
                value = None
            else:
                try:
                    value = float(token) if "." in token else int(token)
                except ValueError:
                    return None
            values.append(value)
        return tuple(values) if values else None

    @staticmethod
    def _expressions(table: TableSchema, column: ColumnDef) -> list[str]:
        expressions = list(column.check_expressions)
        expressions.extend(item.expression for item in table.check_constraints)
        return list(dict.fromkeys(value for value in expressions if value))

    def _compile_constraint_hints(self) -> None:
        for table_name, table in self.schema.tables.items():
            for column in table.columns:
                key = (table_name, column.name.casefold())
                for expression in self._expressions(table, column):
                    parsed = self._parse_enum(expression, column.name)
                    if parsed:
                        values = list(self._enum_cache.get(key, ()))
                        values.extend(value for value in parsed if value not in values)
                        self._enum_cache[key] = tuple(values)
                bounds = self._numeric_bounds(table, column)
                if bounds != (None, None):
                    self._bounds_cache[key] = bounds

    def _numeric_bounds(self, table: TableSchema, column: ColumnDef) -> tuple[float | None, float | None]:
        minimum: float | None = None
        maximum: float | None = None
        identifier = rf'["`\[]?{re.escape(column.name)}["`\]]?'
        number = r"(-?\d+(?:\.\d+)?)"
        for expression in self._expressions(table, column):
            # A regex scan cannot safely infer interval semantics from OR/NOT
            # expressions: e.g. (amount < 0 OR amount > 100) is not [0, 100].
            if re.search(r"(?i)\b(OR|NOT)\b", expression):
                continue
            between = re.search(rf"(?is){identifier}\s+BETWEEN\s+{number}\s+AND\s+{number}", expression)
            if between:
                low, high = float(between.group(1)), float(between.group(2))
                minimum = low if minimum is None else max(minimum, low)
                maximum = high if maximum is None else min(maximum, high)
            for match in re.finditer(rf"(?is){identifier}\s*(>=|>|<=|<|=)\s*{number}", expression):
                operator, value = match.group(1), float(match.group(2))
                if operator in (">", ">="):
                    adjusted = value + (1 if operator == ">" and column.kind == ColumnKind.INTEGER else 0.01 if operator == ">" else 0)
                    minimum = adjusted if minimum is None else max(minimum, adjusted)
                elif operator in ("<", "<="):
                    adjusted = value - (1 if operator == "<" and column.kind == ColumnKind.INTEGER else 0.01 if operator == "<" else 0)
                    maximum = adjusted if maximum is None else min(maximum, adjusted)
                else:
                    minimum = value if minimum is None else max(minimum, value)
                    maximum = value if maximum is None else min(maximum, value)
        return minimum, maximum

    def constrained_candidate(self, table: TableSchema, column: ColumnDef, candidate: Any) -> Any:
        """Respect declared CHECK enums/ranges when choosing a candidate value."""
        key = (table.name, column.name.casefold())
        allowed = self._enum_cache.get(key)
        if allowed:
            choices = [value for value in allowed if value is not None or column.nullable]
            if choices:
                return choices[self.stats.integer(0, len(choices) - 1)]
        if column.kind not in (ColumnKind.INTEGER, ColumnKind.DECIMAL):
            return candidate
        low, high = self._bounds_cache.get(key, (None, None))
        if low is None and high is None:
            return candidate
        if column.kind == ColumnKind.INTEGER:
            if low is None and high is None:
                return candidate
            low = min(0, int(high) - 100) if low is None else int(low)
            high = max(100, int(low) + 100) if high is None else int(high)
            if high < low:
                raise ValueError(
                    f"CHECK constraints for {table.name}.{column.name} have no supported numeric interval."
                )
            return self.stats.integer(low, high)
        if low is None and high is None:
            return candidate
        low = min(0.0, float(high) - 100.0) if low is None else float(low)
        high = max(100.0, float(low) + 100.0) if high is None else float(high)
        if high < low:
            raise ValueError(
                f"CHECK constraints for {table.name}.{column.name} have no supported numeric interval."
            )
        return self.stats.decimal(low, high, 2)

    def cohere_row(self, table: TableSchema, row: dict[str, Any], parent_rows: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
        """No implicit business-field mutation: explicit semantic rules own this step."""
        return dict(row)

    def synchronise_datasets(
        self,
        valid_records: dict[str, list[dict[str, Any]]],
        valid_edge_records: dict[str, list[dict[str, Any]]],
        deferred_updates: list[Any] | None = None,
        row_is_valid: Any = None,
    ) -> list[str]:
        """Reserved integration hook; all semantic reconciliation is rules-driven."""
        return []

    @staticmethod
    def _materialise_deferred(
        table_name: str, rows: list[dict[str, Any]], deferred_updates: list[Any] | None
    ) -> list[dict[str, Any]]:
        materialised = [dict(row) for row in rows]
        for update in deferred_updates or []:
            if update.table != table_name:
                continue
            for row in materialised:
                if row.get(update.primary_key_column) == update.primary_key_value:
                    row[update.column] = update.value
        return materialised

    def audit_foreign_keys(
        self,
        valid_records: dict[str, list[dict[str, Any]]],
        valid_edge_records: dict[str, list[dict[str, Any]]],
        deferred_updates: list[Any] | None = None,
    ) -> list[str]:
        """Fail closed for dangling non-composite FK values in valid datasets."""
        datasets = {
            name: self._materialise_deferred(name, rows, deferred_updates)
            for name, rows in valid_records.items()
        }
        for name, rows in valid_edge_records.items():
            # Edge records are a separate population and must not inherit
            # deferred FK updates by accidentally matching a reused primary key.
            datasets.setdefault(name, []).extend(dict(row) for row in rows)

        issues: list[str] = []
        for child_name, child_schema in self.schema.tables.items():
            for fk in child_schema.foreign_keys:
                if fk.is_composite or not fk.referenced_column:
                    continue
                parent_values = {
                    row.get(fk.referenced_column)
                    for row in datasets.get(fk.referenced_table, [])
                    if row.get(fk.referenced_column) is not None
                }
                for index, row in enumerate(datasets.get(child_name, []), start=1):
                    value = row.get(fk.column)
                    child_column = child_schema.column(fk.column)
                    if value is None:
                        if child_column is not None and not child_column.nullable:
                            issues.append(f"{child_name} سجل {index}: المفتاح الإلزامي {fk.column} فارغ.")
                        continue
                    if value not in parent_values:
                        issues.append(
                            f"{child_name} سجل {index}: {fk.column}={value!r} لا يشير إلى "
                            f"{fk.referenced_table}.{fk.referenced_column}."
                        )
        return issues
