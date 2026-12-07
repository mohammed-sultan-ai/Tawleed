"""Formatting helpers for the Arabic RTL dashboard."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pandas as pd

from core.schema_models import DatabaseSchema, GenerationResult, ValidationSummary


def arabic_bool(value: bool | None) -> str:
    if value is None:
        return "—"
    return "نعم" if value else "لا"


def display_value(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    return str(value)


def table_dataframe(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Build a display-only DataFrame; internal metadata is never mixed into columns."""
    if not rows:
        return pd.DataFrame({"النتيجة": ["لا توجد سجلات"]})
    return pd.DataFrame(rows).map(display_value)


def schema_summary_rows(schema: DatabaseSchema) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, table in schema.tables.items():
        pk = ", ".join(table.primary_key.columns) if table.primary_key else "—"
        fks = ", ".join(f"{fk.column} → {fk.referenced_table}.{fk.referenced_column}" for fk in table.foreign_keys) or "—"
        uniques = ", ".join(", ".join(u.columns) for u in table.unique_constraints) or "—"
        checks = len(table.check_constraints)
        not_null = sum(1 for c in table.columns if not c.nullable)
        defaults = sum(1 for c in table.columns if c.default)
        rows.append(
            {
                "الجدول": name,
                "عدد الأعمدة": len(table.columns),
                "المفتاح الأساسي": pk,
                "المفاتيح الخارجية": fks,
                "أعمدة NOT NULL": not_null,
                "قيود UNIQUE": uniques,
                "قيود CHECK": checks,
                "قيم افتراضية": defaults,
            }
        )
    return rows


def result_metrics(result: GenerationResult) -> dict[str, int]:
    return {
        "عدد الجداول": len(result.parsed_schema.tables),
        "السجلات الصالحة": result.total_valid_records,
        "حالات الحواف الصالحة": result.total_valid_edge_records,
        "اختبارات المخالفات": result.total_invalid_records,
    }


def validation_metrics(summary: ValidationSummary) -> dict[str, int]:
    return {
        "إجمالي الاختبارات": summary.total_records_tested,
        "إدراجات ناجحة": summary.successfully_inserted,
        "إدراجات فاشلة": summary.failed_insertions,
        "حالات تعذر إثبات سبب رفضها": summary.unverified_failures,
        "خالفات FK": summary.foreign_key_violations,
        "خالفات NOT NULL": summary.not_null_violations,
        "خالفات UNIQUE": summary.unique_violations,
        "خالفات CHECK": summary.check_violations,
        "أخطاء أخرى": summary.other_sql_errors,
    }
