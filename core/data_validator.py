"""Real SQLite execution and verification.

Valid rows are inserted for real; deliberately invalid rows are tested in
SAVEPOINTs and rolled back so they never pollute the valid dataset.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime
from typing import Any

from .schema_models import (
    EdgeCaseRecord,
    ForeignKey,
    GenerationResult,
    TableSchema,
    ValidationDetail,
    ValidationSummary,
)


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _parameter(value: Any) -> Any:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return sqlite3.Binary(value)
    return value


def classify_error(message: str) -> str:
    upper = message.upper()
    if "NOT NULL" in upper:
        return "NOT NULL"
    if "UNIQUE" in upper or "PRIMARY KEY" in upper:
        return "UNIQUE"
    if "FOREIGN KEY" in upper:
        return "FOREIGN KEY"
    if "CHECK" in upper:
        return "CHECK"
    if "DATATYPE" in upper or "TYPE" in upper:
        return "TYPE"
    return "OTHER"


def _normalise_identifier(value: str) -> str:
    return value.strip().strip('"`[]').casefold()


def _normalise_expression(value: str) -> str:
    # SQLite omits identifier quotes in some CHECK error messages. Remove only
    # quoting and whitespace; do not rewrite operators or expression content.
    return re.sub(r"\s+", "", value).replace('"', "").replace("`", "").replace("[", "").replace("]", "").casefold()


def _reported_columns(message: str, marker: str) -> tuple[str, ...] | None:
    """Parse SQLite's `table.column[, table.column...]` constraint detail."""
    _, separator, detail = message.partition(marker)
    if not separator or not detail.strip():
        return None
    pieces = [piece.strip() for piece in detail.split(",")]
    columns: list[str] = []
    for piece in pieces:
        if "." not in piece:
            return None
        columns.append(_normalise_identifier(piece.rsplit(".", 1)[-1]))
    return tuple(columns) if columns else None


def _parent_values(result: GenerationResult, foreign_key: ForeignKey) -> set[Any] | None:
    parent_table = foreign_key.referenced_table
    parent_schema = result.parsed_schema.tables.get(parent_table)
    referenced_column = foreign_key.referenced_column
    if not referenced_column and parent_schema and parent_schema.primary_key:
        if len(parent_schema.primary_key.columns) == 1:
            referenced_column = parent_schema.primary_key.columns[0]
    if not referenced_column:
        return None

    rows = list(result.valid_records.get(parent_table, []))
    rows.extend(result.valid_edge_records.get(parent_table, []))
    if not rows:
        return None
    return {row.get(referenced_column) for row in rows if row.get(referenced_column) is not None}


def _foreign_key_signature(foreign_key: ForeignKey) -> str:
    return (
        f"{foreign_key.column}->{foreign_key.referenced_table}."
        f"{foreign_key.referenced_column}"
    )


class DataValidator:
    def __init__(self) -> None:
        self.connection: sqlite3.Connection | None = None

    def _insert(self, table: str, row: dict[str, Any]) -> None:
        if self.connection is None:
            raise RuntimeError("SQLite connection is not open")
        columns = list(row.keys())
        sql = (
            f"INSERT INTO {_quote(table)} ({', '.join(_quote(c) for c in columns)}) "
            f"VALUES ({', '.join('?' for _ in columns)})"
        )
        self.connection.execute(sql, [_parameter(row[c]) for c in columns])

    def _record_error(self, summary: ValidationSummary, error_type: str, detail: ValidationDetail) -> None:
        mapping = {
            "NOT NULL": "not_null_violations",
            "UNIQUE": "unique_violations",
            "FOREIGN KEY": "foreign_key_violations",
            "CHECK": "check_violations",
            "OTHER": "other_sql_errors",
            "TYPE": "other_sql_errors",
        }
        field = mapping.get(error_type, "other_sql_errors")
        setattr(summary, field, getattr(summary, field) + 1)
        summary.details.append(detail)

    def _insert_valid(
        self,
        result: GenerationResult,
        summary: ValidationSummary,
        dataset: dict[str, list[dict[str, Any]]],
        record_type: str,
    ) -> None:
        for table in result.insertion_order:
            for index, row in enumerate(dataset.get(table, [])):
                detail = ValidationDetail(
                    table=table,
                    row_index=index,
                    record_type=record_type,  # type: ignore[arg-type]
                    status="SUCCESS",
                )
                try:
                    self._insert(table, row)
                    summary.successfully_inserted += 1
                except sqlite3.Error as exc:
                    error_type = classify_error(str(exc))
                    detail.status = "UNEXPECTED_FAILURE"
                    detail.error_type = error_type
                    detail.message = str(exc)
                    self._record_error(summary, error_type, detail)
                    summary.unexpected_failures += 1

    def _apply_deferred_updates(self, result: GenerationResult, summary: ValidationSummary) -> None:
        if self.connection is None:
            return
        for update in result.deferred_updates:
            pk = _quote(update.primary_key_column)
            sql = f"UPDATE {_quote(update.table)} SET {_quote(update.column)} = ? WHERE {pk} = ?"
            try:
                cursor = self.connection.execute(
                    sql, (_parameter(update.value), _parameter(update.primary_key_value))
                )
                if cursor.rowcount != 1:
                    summary.unexpected_failures += 1
                    summary.setup_errors.append(
                        f"التحديث المؤجل في {update.table} طابق {cursor.rowcount} سجلًا؛ المتوقع سجل واحد."
                    )
            except sqlite3.Error as exc:
                summary.unexpected_failures += 1
                summary.setup_errors.append(f"تحديث مؤجل فشل في {update.table}: {exc}")

    @staticmethod
    def _unverified(message: str) -> tuple[str, str]:
        return "UNVERIFIED_FAILURE", message

    def _assess_intended_failure(
        self,
        result: GenerationResult,
        table_name: str,
        row: dict[str, Any],
        metadata: EdgeCaseRecord | None,
        error_type: str,
        error_message: str,
    ) -> tuple[str, str]:
        """Prove that SQLite rejected the record for the exact intended target.

        SQLite groups PRIMARY KEY and UNIQUE under the same error wording and
        gives a generic message for FOREIGN KEY. We therefore validate the
        reported columns where available and independently inspect FK values.
        Missing/ambiguous metadata fails closed as UNVERIFIED_FAILURE.
        """
        if metadata is None:
            return self._unverified(
                "رفض SQLite السجل، لكن لا توجد بيانات وصفية تحدد القيد المقصود؛ لا يمكن إثبات سبب الرفض."
            )
        if metadata.category != "constraint_violation" or metadata.expected_validation_outcome != "expected_failure":
            return self._unverified("بيانات وصف الاختبار لا تصفه كمخالفة مقصودة قابلة للتحقق.")

        intended = (metadata.intended_constraint or "").strip().upper()
        columns = tuple(_normalise_identifier(name) for name in metadata.intended_columns)
        if not intended or intended not in {"PRIMARY KEY", "UNIQUE", "FOREIGN KEY", "NOT NULL", "CHECK"}:
            return self._unverified(f"نوع القيد المقصود غير معروف: {metadata.intended_constraint!r}.")
        if not columns:
            return self._unverified("بيانات الاختبار لا تحتوي على أسماء أعمدة القيد المستهدف.")

        table = result.parsed_schema.tables.get(table_name)
        if table is None:
            return self._unverified(f"تعذّر العثور على مخطط الجدول {table_name} للتحقق من القيد.")
        if _normalise_identifier(metadata.column) not in columns:
            return self._unverified("عمود الاختبار لا يطابق قائمة أعمدة القيد المستهدف.")
        if any(table.column(column_name) is None for column_name in columns):
            return self._unverified("أحد أعمدة القيد المستهدف غير موجود في مخطط الجدول.")

        expected_error = "UNIQUE" if intended == "PRIMARY KEY" else intended
        if error_type != expected_error:
            return (
                "UNEXPECTED_FAILURE",
                f"كان الاختبار يستهدف {intended}، لكن SQLite رفض السجل بسبب {error_type}: {error_message}",
            )

        if intended in {"PRIMARY KEY", "UNIQUE"}:
            actual = _reported_columns(error_message, "constraint failed:")
            if actual is None:
                return self._unverified("SQLite لم يعرض أعمدة القيد في رسالة الرفض؛ تعذّر مطابقة القيد بدقة.")
            if actual != columns:
                return (
                    "UNEXPECTED_FAILURE",
                    f"كان الاختبار يستهدف {intended} على {columns}، لكن SQLite أبلغ عن تعارض في {actual}.",
                )
            if intended == "PRIMARY KEY":
                declared = tuple(_normalise_identifier(name) for name in (table.primary_key.columns if table.primary_key else []))
                if declared != columns:
                    return self._unverified("الأعمدة المسجلة للاختبار لا تطابق المفتاح الأساسي المعرّف في المخطط.")
            else:
                single_unique = (
                    len(columns) == 1
                    and (column := table.column(columns[0])) is not None
                    and column.unique
                )
                composite_unique = any(
                    tuple(_normalise_identifier(name) for name in constraint.columns) == columns
                    for constraint in table.unique_constraints
                )
                if not (single_unique or composite_unique):
                    return self._unverified("الأعمدة المسجلة للاختبار لا تطابق قيد UNIQUE في المخطط.")
            return "EXPECTED_FAILURE", f"رُفض السجل بسبب قيد {intended} المستهدف على الأعمدة {columns}."

        if intended == "NOT NULL":
            if len(columns) != 1:
                return self._unverified("اختبار NOT NULL يجب أن يستهدف عمودًا واحدًا.")
            actual = _reported_columns(error_message, "constraint failed:")
            if actual is None:
                return self._unverified("تعذّر استخراج العمود الذي رفضه قيد NOT NULL من رسالة SQLite.")
            if actual != columns:
                return (
                    "UNEXPECTED_FAILURE",
                    f"كان الاختبار يستهدف NOT NULL على {columns}، لكن SQLite أبلغ عن {actual}.",
                )
            column = table.column(columns[0])
            primary_columns = set(table.primary_key.columns if table.primary_key else [])
            if column is None or (column.nullable and column.name not in primary_columns):
                return self._unverified("العمود المستهدف غير معرّف كـ NOT NULL في المخطط.")
            return "EXPECTED_FAILURE", f"رُفض NULL بسبب قيد NOT NULL المستهدف على {columns[0]}."

        if intended == "CHECK":
            if len(columns) != 1 or not metadata.intended_detail:
                return self._unverified("بيانات CHECK تحتاج عمودًا واحدًا وتعبير القيد الأصلي.")
            reported = error_message.partition("CHECK constraint failed:")[2].strip()
            if not reported:
                return self._unverified("رسالة SQLite لا تحدد اسم أو تعبير CHECK الذي تسبب في الرفض.")
            expected_expression = _normalise_expression(metadata.intended_detail)
            expected_name = _normalise_identifier(metadata.intended_constraint_name or "")
            reported_normalised = _normalise_expression(reported)
            matching_constraint = next(
                (
                    constraint for constraint in table.check_constraints
                    if _normalise_expression(constraint.expression) == expected_expression
                    and columns[0] in {
                        _normalise_identifier(name) for name in constraint.columns
                    }
                ),
                None,
            )
            if matching_constraint is None:
                return self._unverified("تعبير CHECK المسجل للاختبار غير موجود في مخطط الجدول.")
            name_matches = bool(expected_name) and _normalise_identifier(reported) == expected_name
            expression_matches = reported_normalised == expected_expression
            # SQLite can report the column name rather than the expression
            # for an inline column CHECK. This is conclusive only when exactly
            # one CHECK applies to that column; multiple checks would be
            # indistinguishable from SQLite's message alone.
            column_matches = _normalise_identifier(reported) == columns[0]
            checks_for_column = [
                constraint for constraint in table.check_constraints
                if columns[0] in {
                    _normalise_identifier(name) for name in constraint.columns
                }
            ]
            if column_matches and len(checks_for_column) > 1 and not (name_matches or expression_matches):
                return self._unverified(
                    f"SQLite أبلغ عن العمود {reported!r} فقط، ويوجد أكثر من CHECK عليه؛ لا يمكن تحديد القيد بدقة."
                )
            if not (name_matches or expression_matches or (column_matches and len(checks_for_column) == 1)):
                return (
                    "UNEXPECTED_FAILURE",
                    f"كان الاختبار يستهدف CHECK {metadata.intended_detail!r}، لكن SQLite أبلغ عن {reported!r}.",
                )
            return "EXPECTED_FAILURE", f"رُفض السجل بسبب CHECK المستهدف: {metadata.intended_detail}."

        # FOREIGN KEY error messages do not identify the failing column. Prove
        # the intended FK is absent and all other non-NULL FKs remain valid.
        if len(columns) != 1 or not metadata.intended_detail:
            return self._unverified("اختبار FOREIGN KEY يحتاج عمودًا واحدًا وتوقيع العلاقة المستهدفة.")
        target_column = columns[0]
        target_fk = next(
            (fk for fk in table.foreign_keys if _normalise_identifier(fk.column) == target_column),
            None,
        )
        if target_fk is None or _foreign_key_signature(target_fk) != metadata.intended_detail:
            return self._unverified("توقيع المفتاح الخارجي المستهدف لا يطابق العلاقة المسجلة في المخطط.")
        target_value = row.get(target_fk.column)
        parent_values = _parent_values(result, target_fk)
        if target_value is None or parent_values is None:
            return self._unverified("لا تتوفر بيانات كافية لإثبات أن قيمة المفتاح الخارجي المستهدف غير موجودة.")
        if target_value in parent_values:
            return (
                "UNEXPECTED_FAILURE",
                "قيمة المفتاح الخارجي المستهدف موجودة في جدول الأب؛ سبب رفض SQLite ليس هذا المفتاح.",
            )
        for other_fk in table.foreign_keys:
            if other_fk.column == target_fk.column:
                continue
            other_value = row.get(other_fk.column)
            if other_value is None:
                continue
            other_parent_values = _parent_values(result, other_fk)
            if other_parent_values is None:
                return self._unverified(
                    f"تعذّر التحقق من المفتاح الخارجي الآخر {other_fk.column} لعزل سبب الرفض."
                )
            if other_value not in other_parent_values:
                return (
                    "UNEXPECTED_FAILURE",
                    f"السجل يحتوي أيضًا على مفتاح خارجي غير صالح في {other_fk.column}؛ لا يمكن نسبة الرفض إلى الهدف وحده.",
                )
        return "EXPECTED_FAILURE", f"رُفض السجل بسبب المفتاح الخارجي المستهدف {metadata.intended_detail}."

    def _test_invalid(self, result: GenerationResult, summary: ValidationSummary) -> None:
        if self.connection is None:
            return

        metadata_by_row: dict[tuple[str, int], EdgeCaseRecord] = {}
        ambiguous_keys: set[tuple[str, int]] = set()
        for item in result.edge_case_metadata:
            if item.category != "constraint_violation" or item.row_index is None:
                continue
            key = (item.table, item.row_index)
            if key in metadata_by_row:
                ambiguous_keys.add(key)
            else:
                metadata_by_row[key] = item

        seen_keys: set[tuple[str, int]] = set()
        table_order = list(result.insertion_order)
        table_order.extend(name for name in result.invalid_records if name not in table_order)
        for table in table_order:
            for index, row in enumerate(result.invalid_records.get(table, [])):
                key = (table, index)
                seen_keys.add(key)
                metadata = metadata_by_row.get(key)
                if key in ambiguous_keys:
                    metadata = None
                savepoint = f"sp_{len(summary.details)}"
                self.connection.execute(f"SAVEPOINT {_quote(savepoint)}")
                try:
                    self._insert(table, row)
                    self.connection.execute(f"ROLLBACK TO {_quote(savepoint)}")
                    self.connection.execute(f"RELEASE {_quote(savepoint)}")
                    detail = ValidationDetail(
                        table=table,
                        row_index=index,
                        record_type="invalid_test",
                        status="UNEXPECTED_SUCCESS",
                        message="السجل المخالف قُبل فعلياً من SQLite",
                    )
                    summary.details.append(detail)
                    summary.unexpected_successes += 1
                except sqlite3.Error as exc:
                    try:
                        self.connection.execute(f"ROLLBACK TO {_quote(savepoint)}")
                        self.connection.execute(f"RELEASE {_quote(savepoint)}")
                    except sqlite3.Error:
                        pass
                    error_type = classify_error(str(exc))
                    if key in ambiguous_keys:
                        status, message = self._unverified(
                            "توجد أكثر من بيانات وصفية للسجل نفسه؛ تعذّر تحديد القيد المقصود دون التباس."
                        )
                    else:
                        status, message = self._assess_intended_failure(
                            result, table, row, metadata, error_type, str(exc)
                        )
                    detail = ValidationDetail(
                        table=table,
                        row_index=index,
                        record_type="invalid_test",
                        status=status,  # type: ignore[arg-type]
                        error_type=error_type,
                        message=message,
                    )
                    self._record_error(summary, error_type, detail)
                    if status == "EXPECTED_FAILURE":
                        summary.expected_failures += 1
                    elif status == "UNVERIFIED_FAILURE":
                        summary.unverified_failures += 1
                    else:
                        summary.unexpected_failures += 1

        # Orphaned metadata means an intended test was described but no matching
        # invalid row was supplied. Do not silently count it as tested.
        for key in metadata_by_row:
            if key not in seen_keys:
                summary.unverified_failures += 1
                summary.setup_errors.append(
                    f"بيانات وصفية يتيمة لا تطابق سجلًا مخالفًا: الجدول {key[0]}، الفهرس {key[1]}."
                )
        for key in ambiguous_keys:
            if key not in seen_keys:
                summary.unverified_failures += 1
                summary.setup_errors.append(
                    f"بيانات وصفية مكررة لا تطابق سجلًا مخالفًا: الجدول {key[0]}، الفهرس {key[1]}."
                )

    def validate(self, result: GenerationResult) -> ValidationSummary:
        summary = ValidationSummary(
            valid_records_tested=result.total_valid_records,
            valid_edge_records_tested=result.total_valid_edge_records,
            invalid_tests_tested=result.total_invalid_records,
        )
        summary.total_records_tested = (
            summary.valid_records_tested + summary.valid_edge_records_tested + summary.invalid_tests_tested
        )

        connection = sqlite3.connect(":memory:")
        self.connection = connection
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            for ddl in result.parsed_schema.sqlite_ddl:
                try:
                    connection.execute(ddl)
                except sqlite3.Error as exc:
                    summary.setup_errors.append(f"DDL: {exc}")

            self._insert_valid(result, summary, result.valid_records, "valid")
            self._insert_valid(result, summary, result.valid_edge_records, "valid_edge")
            self._apply_deferred_updates(result, summary)

            fk_rows = connection.execute("PRAGMA foreign_key_check").fetchall()
            summary.pragma_foreign_key_check = [" | ".join(str(part) for part in row) for row in fk_rows]
            integrity_row = connection.execute("PRAGMA integrity_check").fetchone()
            summary.pragma_integrity_check = str(integrity_row[0]) if integrity_row else "unknown"

            self._test_invalid(result, summary)
        finally:
            connection.close()
            self.connection = None

        summary.failed_insertions = (
            summary.expected_failures + summary.unexpected_failures + summary.unverified_failures
        )
        problems = (
            summary.unexpected_failures > 0
            or summary.unexpected_successes > 0
            or summary.unverified_failures > 0
            or bool(summary.pragma_foreign_key_check)
            or summary.pragma_integrity_check.lower() != "ok"
            or bool(summary.setup_errors)
        )
        summary.status = "UNEXPECTED_FAILURE" if problems else "SUCCESS"
        return summary
