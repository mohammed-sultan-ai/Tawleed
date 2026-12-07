"""Post-generation checks for cross-row business rules the SQLite DDL cannot express."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .schema_models import DatabaseSchema, GenerationResult
from .deferred_updates import materialize_deferred_updates
from .semantic_rules_engine import SemanticRulesEngine


def _date_value(value: Any) -> date | datetime | None:
    if isinstance(value, (date, datetime)):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if len(text) == 10:
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None


def _compare_temporal_values(actual: date | datetime, reference: date | datetime, rule_type: str) -> tuple[bool | None, str | None]:
    """Compare dates without silently guessing timezone semantics."""
    actual_is_datetime = isinstance(actual, datetime)
    reference_is_datetime = isinstance(reference, datetime)

    if actual_is_datetime != reference_is_datetime:
        if actual_is_datetime:
            reference = datetime(reference.year, reference.month, reference.day)
        else:
            actual = datetime(actual.year, actual.month, actual.day)
        actual_is_datetime = reference_is_datetime = True

    if actual_is_datetime and reference_is_datetime:
        actual_aware = actual.utcoffset() is not None
        reference_aware = reference.utcoffset() is not None
        if actual_aware != reference_aware:
            return None, "لا يمكن مقارنة تاريخ يتضمن منطقة زمنية بتاريخ بلا منطقة زمنية؛ وحّد صيغة التواريخ أولًا."

    try:
        passed = actual >= reference if rule_type == "date_after" else actual <= reference
    except TypeError:
        return None, "تعذرت مقارنة القيمتين الزمنيتين بسبب اختلاف نوع أو صيغة التاريخ."
    return passed, None


def _reference_value(
    schema: DatabaseSchema,
    result: GenerationResult,
    table_name: str,
    row: dict[str, Any],
    rule: dict[str, Any],
) -> tuple[Any, str | None]:
    if rule.get("self_column"):
        return row.get(rule["self_column"]), None

    via_fk = rule.get("via_fk")
    if not via_fk:
        return None, "لا يوجد عمود مرجعي محدد"
    table = schema.tables.get(table_name)
    fk_column = table.column(via_fk) if table else None
    if fk_column is None or fk_column.foreign_key is None:
        return None, f"{table_name}.{via_fk} ليس مفتاحًا خارجيًا معروفًا"
    fk = fk_column.foreign_key
    fk_value = row.get(via_fk)
    if fk_value is None:
        return None, None
    parent_rows = list(result.valid_records.get(fk.referenced_table, []))
    parent_rows.extend(result.valid_edge_records.get(fk.referenced_table, []))
    parent = next((item for item in parent_rows if item.get(fk.referenced_column) == fk_value), None)
    if parent is None:
        return None, f"تعذر العثور على السجل الأب {fk.referenced_table} بقيمة {fk_value}"
    return parent.get(rule.get("parent_column", "")), None


def validate_generation_business_rules(
    schema: DatabaseSchema,
    result: GenerationResult,
    rules: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Return violations for supported date/copy rules; [] means no detected violations."""
    rules = rules or {}
    issues: list[dict[str, Any]] = []
    rule_groups = (
        ("date_follows_parent", "date_after"),
        ("date_before_parent", "date_before_or_equal"),
        ("copy_from_parent", "copy_from_parent"),
    )
    effective_valid_records = materialize_deferred_updates(
        result.valid_records, result.deferred_updates
    )
    datasets = (
        ("valid", effective_valid_records),
        ("valid_edge", result.valid_edge_records),
    )

    for rule_key, rule_type in rule_groups:
        for rule in rules.get(rule_key, []):
            table_name = rule.get("table", "")
            column_name = rule.get("column", "")
            for dataset_name, dataset in datasets:
                for row_index, row in enumerate(dataset.get(table_name, []), start=1):
                    actual = row.get(column_name)
                    reference, reference_error = _reference_value(schema, result, table_name, row, rule)
                    if reference_error:
                        issues.append({
                            "rule_type": rule_type,
                            "table": table_name,
                            "row_index": row_index,
                            "dataset": dataset_name,
                            "message": reference_error,
                        })
                        continue
                    if actual is None or reference is None:
                        # Nullable values are handled by SQL constraints; there is no pair to compare.
                        continue
                    comparison_error = None
                    if rule_type == "copy_from_parent":
                        passed = actual == reference
                    else:
                        actual_date = _date_value(actual)
                        reference_date = _date_value(reference)
                        if actual_date is None or reference_date is None:
                            passed, comparison_error = None, "تعذر تفسير إحدى القيمتين كتاريخ صالح."
                        else:
                            passed, comparison_error = _compare_temporal_values(actual_date, reference_date, rule_type)
                    if rule_type != "copy_from_parent" and comparison_error:
                        issues.append({
                            "rule_type": rule_type,
                            "table": table_name,
                            "row_index": row_index,
                            "dataset": dataset_name,
                            "message": comparison_error,
                        })
                    elif passed is False:
                        issues.append({
                            "rule_type": rule_type,
                            "table": table_name,
                            "row_index": row_index,
                            "dataset": dataset_name,
                            "message": (
                                f"القيمة {actual!s} في {column_name} لا تحقق القاعدة مقابل {reference!s}."
                            ),
                        })

    # Relationship cardinality rules are evaluated against the generated
    # logical dataset. This includes valid edge rows because they are inserted
    # as valid records in SQLite and exported as part of the valid population.
    for rule in rules.get("relationship_counts", []):
        parent_name = rule.get("parent_table", "")
        child_name = rule.get("child_table", "")
        fk_name = rule.get("via_fk", "")
        child_table = schema.tables.get(child_name)
        fk_column = child_table.column(fk_name) if child_table else None
        if fk_column is None or fk_column.foreign_key is None:
            issues.append({
                "rule_type": "relationship_count",
                "table": parent_name,
                "related_table": child_name,
                "message": f"تعذر التحقق من مسار العلاقة {child_name}.{fk_name}.",
            })
            continue
        reference_column = fk_column.foreign_key.referenced_column
        parent_rows = list(effective_valid_records.get(parent_name, []))
        parent_rows.extend(result.valid_edge_records.get(parent_name, []))
        child_rows = list(effective_valid_records.get(child_name, []))
        child_rows.extend(result.valid_edge_records.get(child_name, []))
        minimum = rule.get("minimum")
        maximum = rule.get("maximum")
        for parent_index, parent_row in enumerate(parent_rows, start=1):
            parent_value = parent_row.get(reference_column)
            related_count = sum(1 for child_row in child_rows if child_row.get(fk_name) == parent_value)
            violation = None
            if minimum is not None and related_count < int(minimum):
                violation = f"عدد السجلات التابعة {related_count} أقل من الحد الأدنى {minimum}."
            if maximum is not None and related_count > int(maximum):
                violation = f"عدد السجلات التابعة {related_count} يتجاوز الحد الأقصى {maximum}."
            if violation:
                issues.append({
                    "rule_type": "relationship_count",
                    "table": parent_name,
                    "row_index": parent_index,
                    "related_table": child_name,
                    "via_fk": fk_name,
                    "actual_count": related_count,
                    "minimum": minimum,
                    "maximum": maximum,
                    "message": violation,
                })
    domain_engine = SemanticRulesEngine(schema, rules)
    for item in domain_engine.audit_datasets(
        result.valid_records, result.valid_edge_records, result.deferred_updates
    ):
        issues.append({
            "rule_type": f"domain_semantic:{item.get('rule_type', 'unknown')}",
            "rule_id": item.get("rule"),
            "severity": item.get("severity", "error"),
            "table": item.get("table", ""),
            "column": item.get("column", ""),
            "row_index": item.get("row_index"),
            "dataset": item.get("dataset"),
            "message": item.get("message", ""),
        })
    return issues
