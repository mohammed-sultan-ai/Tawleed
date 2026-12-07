"""Dedicated edge-case engine.

Category A: unusual but valid records (kept with the valid dataset).
Category B: deliberately invalid records (never mixed with valid data).

Every injected case carries metadata for the validation dashboard. Invalid
tests are built so that each one targets a single intended constraint.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any, Callable

from faker import Faker

if TYPE_CHECKING:
    from .relational_manager import CheckEvaluator

from .schema_models import (
    ColumnDef,
    DatabaseSchema,
    EdgeCaseRecord,
    TableSchema,
)
from .statistical_generator import StatisticalGenerator

_UNICODE_SAMPLE = "أحمد عبد الرحمن – éèñ 日本語 🚀"
_SQLI_SAMPLE = "'; DROP TABLE users; --"


@dataclass
class InvalidTestSpec:
    table: str
    row: dict[str, Any]
    column: str
    intended_constraint: str
    value: Any
    description: str
    intended_columns: tuple[str, ...] = ()
    intended_detail: str | None = None
    intended_constraint_name: str | None = None


def _clip(value: str, column: ColumnDef) -> str:
    if column.max_length and len(value) > column.max_length:
        return value[: column.max_length]
    return value


def _json_value(value: Any) -> Any:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return value


class EdgeCaseEngine:
    def __init__(
        self,
        schema: DatabaseSchema,
        valid_records: dict[str, list[dict[str, Any]]],
        stats: StatisticalGenerator,
        fake: Faker,
        evaluator_factory: Callable[[TableSchema], CheckEvaluator],
        skip_valid_edge_tables: set[str] | None = None,
        valid_edge_records: dict[str, list[dict[str, Any]]] | None = None,
    ) -> None:
        self.schema = schema
        self.valid_records = valid_records
        self.stats = stats
        self.fake = fake
        self.evaluator_factory = evaluator_factory
        self.skip_valid_edge_tables = set(skip_valid_edge_tables or set())
        # Valid edge rows are inserted into SQLite before invalid tests. They
        # must therefore be considered when creating fresh PK/UNIQUE values.
        self.valid_edge_records = valid_edge_records or {}
        self.warnings: list[str] = []
        self.violation_metadata: list[EdgeCaseRecord] = []

    def include_valid_edge_records(self, records: dict[str, list[dict[str, Any]]]) -> None:
        """Include valid edge rows in collision checks for later invalid tests."""
        self.valid_edge_records = records or {}

    @staticmethod
    def _base36(value: int) -> str:
        alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        if value == 0:
            return "0"
        result = ""
        while value:
            value, remainder = divmod(value, 36)
            result = alphabet[remainder] + result
        return result

    def _next_unique_value(
        self,
        column: ColumnDef,
        value: Any,
        taken: set[Any],
    ) -> Any | None:
        """Return a type-compatible unused value, or None when exhausted."""
        if column.kind.value == "integer":
            numbers = [item for item in taken if isinstance(item, int) and not isinstance(item, bool)]
            candidate = max(numbers, default=0) + 1
            while candidate in taken:
                candidate += 1
            return candidate

        if column.kind.value == "decimal":
            numbers = [item for item in taken if isinstance(item, (int, float)) and not isinstance(item, bool)]
            candidate = max(numbers, default=0) + 1.0
            while candidate in taken:
                candidate += 1.0
            return candidate

        if isinstance(value, datetime):
            for index in range(1, 10000):
                candidate = value + timedelta(seconds=index)
                if candidate not in taken:
                    return candidate
            return None
        if isinstance(value, date):
            for index in range(1, 10000):
                candidate = value + timedelta(days=index)
                if candidate not in taken:
                    return candidate
            return None
        if isinstance(value, time):
            anchor = datetime.combine(date(2000, 1, 1), value)
            for index in range(1, 86400):
                candidate = (anchor + timedelta(seconds=index)).time()
                if candidate not in taken:
                    return candidate
            return None
        if isinstance(value, bytes):
            for index in range(1, 256):
                candidate = value + bytes([index])
                if candidate not in taken:
                    return candidate
            return None
        if isinstance(value, bool):
            for candidate in (not value, value):
                if candidate not in taken:
                    return candidate
            return None

        base = str(value) if value is not None else column.name
        for index in range(1, 10000):
            suffix = self._base36(index)
            limit = column.max_length
            if limit:
                if len(suffix) > limit:
                    candidate = suffix[-limit:]
                else:
                    candidate = base[: max(0, limit - len(suffix))] + suffix
            else:
                candidate = f"{base}~{index}"
            if candidate not in taken:
                return candidate
        return None

    def _unique_value(self, table: TableSchema, column: ColumnDef, value: Any, existing: list[dict[str, Any]]) -> Any:
        if not column.unique and not column.is_primary_key:
            return value
        # SQL UNIQUE constraints permit multiple NULL values unless the column
        # is also NOT NULL. Preserve NULL instead of fabricating a replacement.
        if value is None and column.nullable:
            return None
        taken = {row.get(column.name) for row in existing}
        if value not in taken:
            return value
        candidate = self._next_unique_value(column, value, taken)
        if candidate is None:
            self.warnings.append(f"تعذّر إيجاد قيمة فريدة في {table.name}.{column.name}")
            return value
        return candidate

    def _check_ok(self, table: TableSchema, row: dict[str, Any]) -> bool:
        outcome = self.evaluator_factory(table).evaluate(row)
        return outcome is not False

    def _fresh_unique_values(
        self,
        table: TableSchema,
        row: dict[str, Any],
        existing: list[dict[str, Any]],
        skip_columns: set[str] | None = None,
    ) -> dict[str, Any] | None:
        """Remove accidental UNIQUE collisions, leaving intended target columns alone.

        Return None when a collision cannot be repaired without breaking a
        foreign key or another constraint; callers must skip that edge case.
        """
        skip = skip_columns or set()
        for column in table.columns:
            if column.unique and not column.is_primary_key and column.name not in skip and column.name in row:
                row[column.name] = self._unique_value(table, column, row[column.name], existing)

        for constraint in table.unique_constraints:
            if any(name in skip for name in constraint.columns):
                continue
            # SQLite treats a UNIQUE tuple containing NULL as non-conflicting.
            if any(row.get(name) is None for name in constraint.columns):
                continue
            key = tuple(row.get(name) for name in constraint.columns)
            taken_keys = {
                tuple(item.get(name) for name in constraint.columns)
                for item in existing
            }
            if key not in taken_keys:
                continue

            target = next(
                (
                    name
                    for name in reversed(constraint.columns)
                    if name not in (table.primary_key.columns if table.primary_key else [])
                ),
                None,
            )
            if not target:
                self.warnings.append(
                    f"تعذّر إصلاح تعارض UNIQUE المركب في {table.name}: جميع أعمدته مفاتيح أساسية"
                )
                return None

            # Only values whose other composite-key components match can
            # conflict with this row's target component.
            other_columns = [name for name in constraint.columns if name != target]
            matching_rows = [
                item for item in existing
                if all(item.get(name) == row.get(name) for name in other_columns)
            ]
            conflicting_values = {item.get(target) for item in matching_rows}
            fk = next((item for item in table.foreign_keys if item.column == target), None)
            if fk:
                pool = list(self.valid_records.get(fk.referenced_table, []))
                pool.extend(self.valid_edge_records.get(fk.referenced_table, []))
                replacement = None
                for parent in pool:
                    candidate = parent.get(fk.referenced_column)
                    if candidate is None or candidate == row.get(target):
                        continue
                    trial_key = tuple(
                        candidate if name == target else row.get(name)
                        for name in constraint.columns
                    )
                    if trial_key not in taken_keys:
                        replacement = candidate
                        break
                if replacement is None:
                    self.warnings.append(
                        f"تم تخطي سجل في {table.name}: لا توجد قيمة مفتاح أجنبي بديلة تحل تعارض UNIQUE المركب"
                    )
                    return None
                row[target] = replacement
                continue

            column = table.column(target)
            if column is None:
                self.warnings.append(f"تعذّر إصلاح UNIQUE المركب في {table.name}.{target}: العمود غير موجود")
                return None
            replacement = self._next_unique_value(column, row.get(target), conflicting_values)
            if replacement is None:
                self.warnings.append(f"تم تخطي سجل في {table.name}: تعذّر إيجاد قيمة فريدة للعمود {target}")
                return None
            row[target] = replacement

        # Re-check all single and composite unique constraints after mutation.
        for column in table.columns:
            if column.name in skip:
                continue
            if column.unique and column.name in row and row[column.name] is not None:
                if any(item.get(column.name) == row[column.name] for item in existing):
                    self.warnings.append(f"تم تخطي سجل في {table.name}: تعذّر حل تعارض UNIQUE في {column.name}")
                    return None
        for constraint in table.unique_constraints:
            if any(name in skip for name in constraint.columns):
                continue
            key = tuple(row.get(name) for name in constraint.columns)
            if any(value is None for value in key):
                continue
            if any(tuple(item.get(name) for name in constraint.columns) == key for item in existing):
                self.warnings.append(f"تم تخطي سجل في {table.name}: تعذّر حل تعارض UNIQUE المركب")
                return None
        return row

    def _fresh_primary_key(
        self,
        table: TableSchema,
        row: dict[str, Any],
        existing: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """Give an edge row a fresh value for every PK component.

        Supporting every component matters for composite and text primary keys;
        keeping only an integer component fresh can still duplicate the key.
        """
        if table.primary_key:
            for name in table.primary_key.columns:
                column = table.column(name)
                if column is None:
                    self.warnings.append(f"تعذّر إنشاء حافة صالحة في {table.name}: عمود المفتاح {name} غير موجود")
                    return None
                taken = {item.get(name) for item in existing}
                current = row.get(name)
                if current in taken:
                    replacement = self._next_unique_value(column, current, taken)
                    if replacement is None:
                        self.warnings.append(
                            f"تم تخطي حافة صالحة في {table.name}: لا توجد قيمة مفتاح جديدة للعمود {name}"
                        )
                        return None
                    row[name] = replacement
        return self._fresh_unique_values(table, row, existing)

    def _fresh_invalid_primary_key(
        self,
        table: TableSchema,
        row: dict[str, Any],
        existing: list[dict[str, Any]],
        index: int,
    ) -> dict[str, Any] | None:
        """Assign a fresh value to every PK component for an isolated violation."""
        if not table.primary_key or not table.primary_key.columns:
            return None
        for name in table.primary_key.columns:
            column = table.column(name)
            if column is None:
                self.warnings.append(f"تعذّر إنشاء اختبار مخالفة في {table.name}: عمود المفتاح {name} غير موجود")
                return None
            taken = {item.get(name) for item in existing if item.get(name) is not None}
            replacement = self._next_unique_value(column, row.get(name), taken)
            if replacement is None:
                self.warnings.append(f"تعذّر إنشاء اختبار مخالفة في {table.name}: لا توجد قيمة مفتاح جديدة للعمود {name}")
                return None
            row[name] = replacement
        return row

    def _absent_parent_value(self, fk: Any, index: int) -> Any | None:
        """Return a parent-key value absent from normal and valid-edge rows."""
        parent_rows = list(self.valid_records.get(fk.referenced_table, []))
        parent_rows.extend(self.valid_edge_records.get(fk.referenced_table, []))
        if not parent_rows:
            return None
        parent_table = self.schema.tables.get(fk.referenced_table)
        ref_col = parent_table.column(fk.referenced_column) if parent_table else None
        taken = {row.get(fk.referenced_column) for row in parent_rows}
        if ref_col is not None and ref_col.kind == "integer":
            numeric = [value for value in taken if isinstance(value, int)]
            candidate = (max(numeric) if numeric else 0) + 100000 + index
            while candidate in taken:
                candidate += 1
            return candidate
        base = f"__NO_SUCH_{fk.referenced_table.upper()}_{index}__"
        candidate = base
        counter = 1
        while candidate in taken:
            candidate = f"{base}_{counter}"
            counter += 1
        return candidate

    def generate_valid_edge_cases(self) -> tuple[dict[str, list[dict[str, Any]]], list[EdgeCaseRecord]]:
        result: dict[str, list[dict[str, Any]]] = {}
        metadata: list[EdgeCaseRecord] = []

        for table_name, rows in self.valid_records.items():
            if table_name in self.skip_valid_edge_tables:
                self.warnings.append(
                    f"تم تخطي إنشاء حواف إضافية صالحة في {table_name} حتى لا تتجاوز حدود عدد السجلات المرتبطة."
                )
                continue
            if not rows:
                continue
            table = self.schema.tables[table_name]
            base = copy.deepcopy(rows[0])
            text_cols = [
                c
                for c in table.columns
                if c.kind in ("text", "unknown") and not c.is_primary_key and c.foreign_key is None
            ]
            numeric_cols = [
                c
                for c in table.columns
                if c.kind in ("integer", "decimal") and not c.is_primary_key and c.foreign_key is None
            ]
            nullable_cols = [c for c in table.columns if c.nullable and not c.is_primary_key and c.foreign_key is None]

            mutations: list[tuple[ColumnDef, Any, str]] = []
            if text_cols:
                col = text_cols[0]
                mutations.append((col, _clip(_UNICODE_SAMPLE, col), "نص عربي ويونيكود مع إيموجي وعلامات خاصة"))
                mutations.append((col, _clip("A" * min(col.max_length or 400, 400), col), "نص طويل جداً ضمن الحد المسموح"))
                if len(text_cols) > 1:
                    mutations.append((text_cols[1], "", "سلسلة فارغة مقبولة حسب القيود"))
                mutations.append((text_cols[-1], _clip(_SQLI_SAMPLE, text_cols[-1]), "نص يشبه حقن SQL يُخزَّن كبيانات عادية"))
            if numeric_cols:
                col = numeric_cols[0]
                for candidate in (0, 1, -1, 999, 100000):
                    trial = copy.deepcopy(base)
                    trial[col.name] = candidate
                    if self._check_ok(table, trial):
                        mutations.append((col, candidate, f"قيمة عددية حدّية ({candidate}) مع احترام CHECK"))
                        break
            if nullable_cols:
                col = nullable_cols[0]
                mutations.append((col, None, "قيمة NULL في عمود يسمح بذلك صراحةً"))

            table_edges: list[dict[str, Any]] = []
            existing = list(rows)
            for column, value, description in mutations[:5]:
                row = self._fresh_primary_key(table, copy.deepcopy(base), existing)
                if row is None:
                    continue
                row[column.name] = self._unique_value(table, column, value, existing)
                if not self._check_ok(table, row):
                    continue
                existing.append(row)
                table_edges.append(row)
                metadata.append(
                    EdgeCaseRecord(
                        table=table_name,
                        column=column.name,
                        category="valid_edge",
                        value=_json_value(row[column.name]),
                        description=description,
                        expected_validation_outcome="success",
                        row_index=len(table_edges) - 1,
                    )
                )
            if table_edges:
                result[table_name] = table_edges
        return result, metadata

    def _check_violation_candidate(
        self, table: TableSchema, row: dict[str, Any]
    ) -> tuple[str, Any, str, str, str | None] | None:
        evaluator = self.evaluator_factory(table)
        check_columns = [constraint.columns for constraint in table.check_constraints]
        for index, (expression, column_names) in enumerate(zip(evaluator.expressions, check_columns)):
            constraint = table.check_constraints[index] if index < len(table.check_constraints) else None
            for column_name in column_names or []:
                column = table.column(column_name)
                if column is None or column.is_primary_key or column.foreign_key is not None:
                    continue
                for operator, delta in ((">=", -1), (">", 0), ("<=", 1), ("<", 0)):
                    match = re.search(rf"{re.escape(operator)}\s*(-?\d+(?:\.\d+)?)", expression)
                    if not match:
                        continue
                    number = float(match.group(1))
                    candidate = number + delta
                    candidate = int(candidate) if column.kind == "integer" and candidate.is_integer() else candidate
                    trial = copy.deepcopy(row)
                    trial[column.name] = candidate
                    if evaluator.evaluate(trial) is False:
                        return (
                            column.name,
                            candidate,
                            f"قيمة تنتهك CHECK: {expression}",
                            expression,
                            constraint.name if constraint else None,
                        )
                if " IN (" in expression.upper():
                    trial = copy.deepcopy(row)
                    trial[column.name] = "__INVALID_VALUE__"
                    if evaluator.evaluate(trial) is False:
                        return (
                            column.name,
                            "__INVALID_VALUE__",
                            f"قيمة خارج القائمة المسموحة في CHECK: {expression}",
                            expression,
                            constraint.name if constraint else None,
                        )
        return None

    def _not_null_candidate(self, table: TableSchema) -> ColumnDef | None:
        for column in table.columns:
            if column.nullable or column.is_primary_key or column.foreign_key is not None:
                continue
            return column
        return None

    def generate_constraint_violations(self) -> dict[str, list[dict[str, Any]]]:
        result: dict[str, list[dict[str, Any]]] = {}
        metadata: list[EdgeCaseRecord] = []
        specs_by_table: dict[str, list[InvalidTestSpec]] = {}

        for table_name, rows in self.valid_records.items():
            if not rows:
                continue
            table = self.schema.tables[table_name]
            base = copy.deepcopy(rows[0])
            # DataValidator inserts both datasets before testing invalid rows.
            # Reusing a key/unique value found in a valid-edge row would make
            # SQLite reject the test for the wrong reason.
            existing = list(rows)
            existing.extend(self.valid_edge_records.get(table_name, []))
            specs: list[InvalidTestSpec] = []
            pk_columns = table.primary_key.columns if table.primary_key else []

            # 1) Intentional PRIMARY KEY duplication. The entire PK tuple is
            # reused while non-PK UNIQUE fields are refreshed so the test has
            # one intended cause even for text and composite primary keys.
            if pk_columns and all(name in base and base.get(name) is not None for name in pk_columns):
                row = self._fresh_unique_values(
                    table, copy.deepcopy(base), existing, skip_columns=set(pk_columns)
                )
                if row is not None:
                    for name in pk_columns:
                        row[name] = base[name]
                if row is not None and self._check_ok(table, row):
                    pk_value = tuple(base.get(name) for name in pk_columns)
                    specs.append(
                        InvalidTestSpec(
                            table_name,
                            row,
                            pk_columns[0],
                            "PRIMARY KEY",
                            pk_value[0] if len(pk_value) == 1 else pk_value,
                            "تكرار متعمد للمفتاح الأساسي مع قيم فريدة في بقية الأعمدة",
                            intended_columns=tuple(pk_columns),
                        )
                    )
                else:
                    self.warnings.append(f"تم تخطي اختبار تكرار PK في {table.name}: تعذّر عزل مخالفة المفتاح عن القيود الأخرى")
            elif not pk_columns:
                self.warnings.append(f"لا يمكن اختبار تكرار PK في {table.name}: لا يوجد مفتاح أساسي معروف")
            else:
                self.warnings.append(f"لا يمكن اختبار تكرار PK في {table.name}: قيم المفتاح الأساسي غير مكتملة أو NULL")

            # 2) UNIQUE on a non-PK column, or the full composite UNIQUE constraint.
            unique_cols = [c for c in table.columns if c.unique and not c.is_primary_key]
            if unique_cols:
                target = unique_cols[0]
                row = self._fresh_invalid_primary_key(table, copy.deepcopy(base), existing, len(specs))
                if row is not None:
                    row = self._fresh_unique_values(table, row, existing, {target.name})
                    if row is None:
                        self.warnings.append(
                            f"تم تخطي اختبار UNIQUE في {table.name}.{target.name}: تعذّر تجهيز بقية القيم دون تعارض"
                        )
                    else:
                        duplicated = next(
                            (item.get(target.name) for item in rows if item.get(target.name) is not None),
                            None,
                        )
                        # SQLite permits multiple NULL values in UNIQUE columns.
                        if duplicated is None:
                            self.warnings.append(
                                f"تم تخطي اختبار UNIQUE في {table.name}.{target.name}: لا توجد قيمة غير فارغة لتكرارها"
                            )
                        else:
                            row[target.name] = duplicated
                            if self._check_ok(table, row):
                                specs.append(
                                    InvalidTestSpec(
                                        table_name,
                                        row,
                                        target.name,
                                        "UNIQUE",
                                        duplicated,
                                        f"تكرار متعمد لقيمة UNIQUE في العمود non-PK {target.name}",
                                        intended_columns=(target.name,),
                                    )
                                )
                            else:
                                self.warnings.append(
                                    f"تم تخطي اختبار UNIQUE في {table.name}.{target.name}: قيم CHECK أخرى تنتهك"
                                )
            elif table.unique_constraints:
                constraint = table.unique_constraints[0]
                row = self._fresh_invalid_primary_key(table, copy.deepcopy(base), existing, len(specs))
                if row is not None:
                    row = self._fresh_unique_values(table, row, existing, set(constraint.columns))
                    if row is None:
                        self.warnings.append(
                            f"تم تخطي اختبار UNIQUE المركب في {table.name}: تعذّر تجهيز بقية القيم دون تعارض"
                        )
                    else:
                        composite_values = {name: base.get(name) for name in constraint.columns}
                        if any(value is None for value in composite_values.values()):
                            self.warnings.append(
                                f"تم تخطي اختبار UNIQUE المركب في {table.name}: يحتوي أحد أعمدته على NULL، وSQLite يسمح بتكراره"
                            )
                        else:
                            for name, value in composite_values.items():
                                row[name] = value
                            if self._check_ok(table, row):
                                specs.append(
                                    InvalidTestSpec(
                                        table_name,
                                        row,
                                        constraint.columns[0],
                                        "UNIQUE",
                                        tuple(base.get(name) for name in constraint.columns),
                                        "تكرار متعمد لقيد UNIQUE المركّب: " + ", ".join(constraint.columns),
                                        intended_columns=tuple(constraint.columns),
                                    )
                                )
                            else:
                                self.warnings.append(
                                    f"تم تخطي اختبار UNIQUE المركب في {table.name}: قيم CHECK أخرى تنتهك"
                                )

            # 3) FOREIGN KEY tests: one per FK, using a value proven absent from the parent pool.
            for fk in table.foreign_keys:
                row = self._fresh_invalid_primary_key(table, copy.deepcopy(base), existing, len(specs))
                if row is None:
                    self.warnings.append(f"لا يمكن اختبار FK في {table.name}.{fk.column}: PK غير قابل للتجديد")
                    continue
                row = self._fresh_unique_values(table, row, existing, {fk.column})
                if row is None:
                    continue
                invalid_parent = self._absent_parent_value(fk, len(specs))
                if invalid_parent is None:
                    self.warnings.append(
                        f"لا يمكن اختبار FK في {table.name}.{fk.column}: لا توجد سجلات أب معروفة"
                    )
                    continue
                row[fk.column] = invalid_parent
                if self._check_ok(table, row):
                    specs.append(
                        InvalidTestSpec(
                            table_name,
                            row,
                            fk.column,
                            "FOREIGN KEY",
                            invalid_parent,
                            "مرجع أب غير موجود فعلياً في " + fk.referenced_table,
                            intended_columns=(fk.column,),
                            intended_detail=(
                                f"{fk.column}->{fk.referenced_table}.{fk.referenced_column}"
                            ),
                        )
                    )
                    existing.append(row)
                else:
                    self.warnings.append(f"تم تخطي اختبار FK في {table.name}.{fk.column}: CHECK غير صالح")

            # 4) NOT NULL on the intended column, with a fresh PK.
            not_null = self._not_null_candidate(table)
            if not_null is not None:
                row = self._fresh_invalid_primary_key(table, copy.deepcopy(base), existing, len(specs))
                if row is not None:
                    row = self._fresh_unique_values(table, row, existing, {not_null.name})
                    if row is not None:
                        row[not_null.name] = None
                    if row is not None and self._check_ok(table, row):
                        specs.append(
                            InvalidTestSpec(
                                table_name,
                                row,
                                not_null.name,
                                "NOT NULL",
                                None,
                                "NULL في عمود NOT NULL المطلوب اختباره",
                                intended_columns=(not_null.name,),
                            )
                        )
                        existing.append(row)
                    else:
                        self.warnings.append(f"تم تخطي اختبار NOT NULL في {table.name}.{not_null.name}: CHECK غير صالح")

            # 5) CHECK violation on the intended column, with a fresh PK.
            violation = self._check_violation_candidate(table, base)
            if violation:
                column_name, value, description, expression, constraint_name = violation
                row = self._fresh_invalid_primary_key(table, copy.deepcopy(base), existing, len(specs))
                if row is not None:
                    row = self._fresh_unique_values(table, row, existing, {column_name})
                    if row is not None:
                        row[column_name] = value
                        specs.append(
                            InvalidTestSpec(
                                table_name,
                                row,
                                column_name,
                                "CHECK",
                                value,
                                description,
                                intended_columns=(column_name,),
                                intended_detail=expression,
                                intended_constraint_name=constraint_name,
                            )
                        )
                        existing.append(row)
                    else:
                        self.warnings.append(f"تم تخطي اختبار CHECK في {table.name}: تعذّر تجهيز بقية القيم دون تعارض")
            else:
                self.warnings.append(
                    f"لم يتم توليد اختبار CHECK في {table.name}: لا توجد قيمة مخالفة يمكن استنتاجها محلياً"
                )

            if specs:
                # Keep the intent metadata beside the exact invalid rows. Do not
                # attempt to recover it from valid_records: those rows are a
                # different dataset and can never be identical to these rows.
                specs_by_table[table_name] = specs
                result[table_name] = [spec.row for spec in specs]

        for table_name, table_specs in specs_by_table.items():
            for index, spec in enumerate(table_specs):
                metadata.append(
                    EdgeCaseRecord(
                        table=table_name,
                        column=spec.column,
                        category="constraint_violation",
                        value=_json_value(spec.value),
                        description=f"[{spec.intended_constraint}] {spec.description}",
                        expected_validation_outcome="expected_failure",
                        row_index=index,
                        intended_constraint=spec.intended_constraint,
                        intended_columns=list(spec.intended_columns),
                        intended_detail=spec.intended_detail,
                        intended_constraint_name=spec.intended_constraint_name,
                    )
                )
        self.violation_metadata = metadata
        return result

    def _match_metadata(
        self,
        row: dict[str, Any],
        table: TableSchema,
        table_name: str,
        intended_constraint: str | None = None,
    ) -> tuple[str, Any, str]:
        """Return an explicit column/value/description for an invalid test."""
        base = self.valid_records[table_name][0]
        if intended_constraint == "PRIMARY KEY" and table.primary_key:
            name = table.primary_key.columns[0]
            return name, row.get(name), "تكرار متعمد للمفتاح الأساسي " + name
        for column in table.columns:
            if column.name in row and row.get(column.name) != base.get(column.name):
                label = intended_constraint or "قيد"
                return column.name, row[column.name], f"اختبار {label} على {column.name}"
        if intended_constraint:
            return next(iter(row)), row.get(next(iter(row))), f"اختبار {intended_constraint}"
        return next(iter(row)), row.get(next(iter(row))), "اختبار مخالفة قيد"
