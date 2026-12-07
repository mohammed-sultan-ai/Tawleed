"""Validated contract for Arabic system-description analysis.

This module deliberately does not import or modify the existing generation engine.
The AI result must be reviewed and compiled into the current engine's schema later.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ARABIC_LETTER = re.compile(r"[\u0621-\u063A\u0641-\u064A\u066E-\u06D3\u06FA-\u06FC\u0750-\u077F\u08A0-\u08B4]")


def _validate_arabic_text(value: str, field_label: str) -> str:
    """Require Arabic wording without rejecting mixed Arabic/technical text."""
    if not _ARABIC_LETTER.search(value):
        raise ValueError(f"{field_label} يجب أن يحتوي على نص عربي")
    return value


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ColumnAnalysis(StrictModel):
    name: str = Field(description="SQL-safe identifier in English; when SQL is supplied, preserve its exact spelling and case; otherwise use snake_case")
    display_name_ar: str = Field(min_length=1)
    sql_type: Literal["INTEGER", "REAL", "TEXT", "BOOLEAN", "DATE", "DATETIME", "TIME", "BLOB", "UNKNOWN"]
    nullable: bool
    primary_key: bool
    unique: bool
    foreign_key_table: str
    foreign_key_column: str
    description_ar: str = Field(min_length=1)
    source: Literal["explicit", "inferred"]

    @field_validator("display_name_ar", "description_ar")
    @classmethod
    def validate_arabic_labels(cls, value: str, info) -> str:
        return _validate_arabic_text(value, info.field_name)

    @field_validator("name")
    @classmethod
    def validate_identifier(cls, value: str) -> str:
        if len(value) > 63 or not _IDENTIFIER.fullmatch(value):
            raise ValueError("يجب أن يكون اسم العمود معرف SQL آمنًا (حروف أو أرقام أو شرطة سفلية) وبحد أقصى 63 حرفًا")
        return value

    @field_validator("foreign_key_table", "foreign_key_column")
    @classmethod
    def validate_optional_identifier(cls, value: str) -> str:
        if value and (len(value) > 63 or not _IDENTIFIER.fullmatch(value)):
            raise ValueError("يجب أن يكون مرجع المفتاح الخارجي معرف SQL آمنًا (حروف أو أرقام أو شرطة سفلية) وبحد أقصى 63 حرفًا")
        return value

    @model_validator(mode="after")
    def validate_foreign_key_pair(self) -> "ColumnAnalysis":
        if bool(self.foreign_key_table) != bool(self.foreign_key_column):
            raise ValueError("يجب تحديد جدول وعمود المرجع معًا للمفتاح الخارجي")
        return self


class TableAnalysis(StrictModel):
    name: str = Field(description="SQL-safe table identifier; when SQL is supplied, preserve exact spelling and case; otherwise use snake_case")
    display_name_ar: str = Field(min_length=1)
    purpose_ar: str = Field(min_length=1)
    is_join_table: bool
    source: Literal["explicit", "inferred"]
    columns: list[ColumnAnalysis] = Field(min_length=1)

    @field_validator("display_name_ar", "purpose_ar")
    @classmethod
    def validate_arabic_labels(cls, value: str, info) -> str:
        return _validate_arabic_text(value, info.field_name)

    @field_validator("name")
    @classmethod
    def validate_identifier(cls, value: str) -> str:
        if len(value) > 63 or not _IDENTIFIER.fullmatch(value):
            raise ValueError("يجب أن يكون اسم الجدول معرف SQL آمنًا (حروف أو أرقام أو شرطة سفلية) وبحد أقصى 63 حرفًا")
        return value

    @model_validator(mode="after")
    def validate_primary_key_columns(self) -> "TableAnalysis":
        """Preserve the actual primary-key shape without inventing a key.

        Zero flagged columns means the SQL table has no primary key. More than
        one flagged column represents the ordered members of a composite key
        (the order remains the column order supplied in the analysis).
        """
        primary_keys = [column for column in self.columns if column.primary_key]
        if any(column.nullable for column in primary_keys):
            raise ValueError("لا يمكن أن يكون أي عمود ضمن المفتاح الأساسي قابلاً للقيم الفارغة")
        return self


def _is_single_column_candidate_key(table: TableAnalysis, column_name: str) -> bool:
    """Return true only when this column is independently unique.

    A member of a composite primary key is not unique by itself. Treating it
    as such would incorrectly turn many-to-one links into one-to-one links and
    would allow invalid foreign-key targets.
    """
    primary_key_columns = [column.name for column in table.columns if column.primary_key]
    column = next((item for item in table.columns if item.name == column_name), None)
    if column is None:
        return False
    return bool(column.unique or primary_key_columns == [column_name])


class RelationshipAnalysis(StrictModel):
    source_table: str
    source_column: str
    target_table: str
    target_column: str
    cardinality: Literal["many_to_one", "one_to_one"]
    description_ar: str = Field(min_length=1)
    source: Literal["explicit", "inferred"]


class BusinessRuleAnalysis(StrictModel):
    rule_type: Literal[
        "not_negative",
        "positive",
        "date_after",
        "date_before_or_equal",
        "unique_combination",
        "minimum_related_records",
        "maximum_related_records",
        "copy_from_parent",
        "same_owner_relationship",
        "other",
    ]
    table: str
    column: str
    related_table: str
    related_column: str
    via_fk: str
    limit: int | None = None
    expression: str
    description_ar: str = Field(min_length=1)
    source: Literal["explicit", "inferred"]


class EdgeCaseAnalysis(StrictModel):
    category: Literal[
        "boundary",
        "invalid_input",
        "relationship",
        "temporal",
        "duplicate",
        "missing_data",
        "business_rule",
    ]
    description_ar: str = Field(min_length=1)
    expected_behavior_ar: str = Field(min_length=1)
    is_valid: bool


class ImprovementSuggestion(StrictModel):
    suggestion_id: str = Field(pattern=r"^S[0-9]{1,3}$")
    category: Literal["integrity", "consistency", "performance", "normalization", "clarity", "other"]
    priority: Literal["low", "medium", "high"]
    title_ar: str = Field(min_length=1)
    issue_ar: str = Field(min_length=1)
    benefit_ar: str = Field(min_length=1)
    recommendation_ar: str = Field(min_length=1)
    affected_objects: list[str]
    requires_schema_change: bool

    @field_validator("title_ar", "issue_ar", "benefit_ar", "recommendation_ar")
    @classmethod
    def validate_arabic_suggestion(cls, value: str, info) -> str:
        return _validate_arabic_text(value, info.field_name)


class SourceAlignmentAssessment(StrictModel):
    """Semantic comparison of the user's description and supplied SQL."""

    status: Literal["not_applicable", "aligned", "partial_mismatch", "fundamental_mismatch", "uncertain"]
    confidence: Literal["high", "medium", "low"]
    summary_ar: str = Field(min_length=1)
    description_scope: list[str] = Field(default_factory=list)
    sql_scope: list[str] = Field(default_factory=list)
    differences: list[str] = Field(default_factory=list)

    @field_validator("summary_ar")
    @classmethod
    def validate_alignment_summary(cls, value: str) -> str:
        return _validate_arabic_text(value, "source_alignment.summary_ar")

    @model_validator(mode="after")
    def validate_alignment_evidence(self) -> "SourceAlignmentAssessment":
        if self.status == "aligned" and self.differences:
            raise ValueError("لا يمكن تصنيف المصدرين كمتوافقين مع وجود اختلافات مسجلة")
        if self.status in {"partial_mismatch", "fundamental_mismatch"} and not self.differences:
            raise ValueError("يجب توثيق الاختلافات عند تصنيف المصدرين كغير متطابقين")
        if self.status in {"aligned", "partial_mismatch", "fundamental_mismatch"} and (not self.description_scope or not self.sql_scope):
            raise ValueError("يتطلب تصنيف التوافق توثيق نطاق الوصف ونطاق SQL كدليل للمقارنة")
        if self.status == "not_applicable" and self.differences:
            raise ValueError("لا تُسجل اختلافات توافق عند تقديم مصدر واحد فقط")
        return self


class SystemAnalysis(StrictModel):
    system_name: str = Field(
        min_length=1,
        description=(
            "اسم عربي موجز وواضح للنظام مستمد من وصف المستخدم أو من أسماء الجداول عند تقديم SQL فقط. "
            "لا تترك الحقل فارغاً؛ إذا تعذر تحديد اسم أدق فاستخدم: نظام قاعدة البيانات."
        ),
    )
    summary_ar: str = Field(min_length=1)
    source_alignment: SourceAlignmentAssessment = Field(
        default_factory=lambda: SourceAlignmentAssessment(
            status="not_applicable",
            confidence="high",
            summary_ar="لم يُطلب فحص توافق بين وصف وSQL لأن المراجعة اعتمدت على مصدر واحد فقط.",
        )
    )
    # Retained as non-serialized compatibility attributes for the legacy, unused Streamlit UI.
    # The Web review contract no longer generates, exposes, or blocks on clarification questions.
    clarification_required: bool = Field(default=False, exclude=True)
    clarifying_questions: list[str] = Field(default_factory=list, exclude=True)
    improvement_suggestions: list[ImprovementSuggestion] = Field(default_factory=list)
    assumptions: list[str]
    tables: list[TableAnalysis]
    relationships: list[RelationshipAnalysis]
    business_rules: list[BusinessRuleAnalysis]
    edge_cases: list[EdgeCaseAnalysis]

    @model_validator(mode="before")
    @classmethod
    def discard_legacy_clarification_questions(cls, value: object) -> object:
        """Ignore deprecated question fields so they can never block Web review."""
        if not isinstance(value, dict):
            return value
        normalized = dict(value)
        normalized.pop("clarification_required", None)
        normalized.pop("clarifying_questions", None)
        return normalized

    @field_validator("summary_ar")
    @classmethod
    def validate_arabic_summary(cls, value: str) -> str:
        return _validate_arabic_text(value, "summary_ar")

    @model_validator(mode="after")
    def validate_internal_references(self) -> "SystemAnalysis":
        table_map = {table.name: table for table in self.tables}
        if len(table_map) != len(self.tables):
            raise ValueError("يوجد أسماء جداول مكررة")
        suggestion_ids = [item.suggestion_id for item in self.improvement_suggestions]
        if len(suggestion_ids) != len(set(suggestion_ids)):
            raise ValueError("معرّفات اقتراحات التحسين يجب أن تكون فريدة داخل المراجعة")
        if not self.tables:
            raise ValueError("لم يستخرج التحليل أي جداول. يجب أن تتضمن المراجعة جدولًا واحدًا على الأقل.")

        for table in self.tables:
            column_names = [column.name for column in table.columns]
            if len(set(column_names)) != len(column_names):
                raise ValueError(f"يوجد أعمدة مكررة في الجدول {table.name}")

        relation_keys: set[tuple[str, str, str, str]] = set()
        for relation in self.relationships:
            source = table_map.get(relation.source_table)
            target = table_map.get(relation.target_table)
            if source is None or target is None:
                raise ValueError("العلاقة تشير إلى جدول غير موجود")
            source_columns = {column.name for column in source.columns}
            target_columns = {column.name for column in target.columns}
            if relation.source_column not in source_columns:
                raise ValueError("العلاقة تشير إلى عمود مصدر غير موجود")
            if relation.target_column not in target_columns:
                raise ValueError("العلاقة تشير إلى عمود هدف غير موجود")
            source_column = next(item for item in source.columns if item.name == relation.source_column)
            target_column = next(item for item in target.columns if item.name == relation.target_column)
            if (source_column.foreign_key_table, source_column.foreign_key_column) != (relation.target_table, relation.target_column):
                raise ValueError("العلاقة لا تطابق تعريف المفتاح الخارجي في العمود المصدر")
            if not _is_single_column_candidate_key(target, target_column.name):
                raise ValueError("العمود المرجعي للمفتاح الخارجي يجب أن يكون مفتاحًا أساسيًا أو فريدًا بصورة منفردة؛ لا يكفي أن يكون جزءًا من مفتاح مركب")
            source_is_unique = _is_single_column_candidate_key(source, source_column.name)
            if relation.cardinality == "one_to_one" and not source_is_unique:
                raise ValueError("علاقة one_to_one تتطلب أن يكون العمود المصدر فريدًا أو مفتاحًا أساسيًا")
            if relation.cardinality == "many_to_one" and source_is_unique:
                raise ValueError("العلاقة موسومة many_to_one لكن عمود المفتاح الخارجي فريد؛ راجع نوع العلاقة")
            relation_key = (relation.source_table, relation.source_column, relation.target_table, relation.target_column)
            if relation_key in relation_keys:
                raise ValueError("تم تكرار العلاقة نفسها أكثر من مرة")
            relation_keys.add(relation_key)

        for table in self.tables:
            for column in table.columns:
                if column.foreign_key_table or column.foreign_key_column:
                    target = table_map.get(column.foreign_key_table)
                    if target is None:
                        raise ValueError(f"المفتاح الخارجي {table.name}.{column.name} يشير إلى جدول غير موجود")
                    if not column.foreign_key_column:
                        raise ValueError(f"المفتاح الخارجي {table.name}.{column.name} لا يحدد العمود المرجعي")
                    if column.foreign_key_column not in {item.name for item in target.columns}:
                        raise ValueError(f"المفتاح الخارجي {table.name}.{column.name} يشير إلى عمود غير موجود")
                    expected_relation = (table.name, column.name, column.foreign_key_table, column.foreign_key_column)
                    if expected_relation not in relation_keys:
                        raise ValueError(f"المفتاح الخارجي {table.name}.{column.name} غير ممثل في قائمة العلاقات")

        for rule in self.business_rules:
            if rule.table and rule.table not in table_map:
                raise ValueError(f"قاعدة العمل تشير إلى جدول غير موجود: {rule.table}")
            if rule.table and rule.column and rule.column not in {c.name for c in table_map[rule.table].columns}:
                raise ValueError(f"قاعدة العمل تشير إلى عمود غير موجود: {rule.table}.{rule.column}")
            if rule.related_table and rule.related_table not in table_map:
                raise ValueError(f"قاعدة العمل تشير إلى جدول مرتبط غير موجود: {rule.related_table}")
            count_rule = rule.rule_type in {"minimum_related_records", "maximum_related_records"}
            if not count_rule and rule.limit is not None:
                raise ValueError("الحقل limit لا يستخدم إلا مع قواعد الحد الأدنى أو الأقصى لعدد السجلات")
            if count_rule:
                if not rule.table or not rule.related_table:
                    raise ValueError("قواعد عدد السجلات تتطلب جدولًا أبًا وجدولًا تابعًا")
                if rule.limit is None or rule.limit < 1:
                    raise ValueError("قواعد عدد السجلات تتطلب حدًا صحيحًا لا يقل عن 1 في الحقل limit")
                child_table = table_map[rule.related_table]
                candidates = [column for column in child_table.columns if column.foreign_key_table == rule.table]
                if rule.via_fk:
                    selected_fk = next((column for column in child_table.columns if column.name == rule.via_fk), None)
                    if selected_fk is None or selected_fk.foreign_key_table != rule.table:
                        raise ValueError("via_fk يجب أن يكون مفتاحًا خارجيًا في الجدول التابع يشير إلى الجدول الأب")
                elif len(candidates) != 1:
                    raise ValueError("حدد via_fk لأن الجدول التابع لا يملك مسار ربط وحيدًا إلى الجدول الأب")
            elif rule.via_fk:
                if not rule.table or not rule.related_table:
                    raise ValueError("via_fk يتطلب تحديد الجدول المصدر والجدول المرتبط")
                source_table = table_map[rule.table]
                selected_fk = next((column for column in source_table.columns if column.name == rule.via_fk), None)
                if selected_fk is None or selected_fk.foreign_key_table != rule.related_table:
                    raise ValueError("via_fk لا يشير إلى مفتاح خارجي من الجدول المصدر إلى الجدول المرتبط")
            related_table_name = rule.related_table or rule.table
            if rule.related_column and related_table_name:
                if related_table_name not in table_map:
                    raise ValueError(f"قاعدة العمل تشير إلى جدول مرجعي غير موجود: {related_table_name}")
                if rule.related_column not in {c.name for c in table_map[related_table_name].columns}:
                    raise ValueError(f"قاعدة العمل تشير إلى عمود مرتبط غير موجود: {related_table_name}.{rule.related_column}")
            if not rule.description_ar.strip():
                raise ValueError(f"قاعدة العمل {rule.rule_type} تحتاج إلى وصف عربي مفهوم")
            if rule.rule_type == "other" and not rule.expression.strip():
                raise ValueError("قاعدة العمل من النوع other تحتاج إلى شرح تفصيلي في expression")

            required_fields: dict[str, tuple[str, ...]] = {
                "not_negative": ("table", "column"),
                "positive": ("table", "column"),
                "date_after": ("table", "column", "related_column"),
                "date_before_or_equal": ("table", "column", "related_column"),
                "unique_combination": ("table", "column", "related_column"),
                "copy_from_parent": ("table", "column", "related_column"),
                "minimum_related_records": ("table", "related_table"),
                "maximum_related_records": ("table", "related_table"),
                "same_owner_relationship": ("table", "related_table", "expression"),
            }
            missing = [field for field in required_fields.get(rule.rule_type, ()) if not getattr(rule, field)]
            if missing:
                raise ValueError(
                    f"قاعدة العمل {rule.description_ar or rule.rule_type} ناقصة الحقول: {', '.join(missing)}"
                )

        count_limits: dict[tuple[str, str, str], dict[str, int]] = {}
        for rule in self.business_rules:
            if rule.rule_type not in {"minimum_related_records", "maximum_related_records"}:
                continue
            child = table_map[rule.related_table]
            candidates = [column for column in child.columns if column.foreign_key_table == rule.table]
            fk_name = rule.via_fk or (candidates[0].name if len(candidates) == 1 else "")
            key = (rule.table, rule.related_table, fk_name)
            limits = count_limits.setdefault(key, {})
            limit_key = "minimum" if rule.rule_type == "minimum_related_records" else "maximum"
            current = limits.get(limit_key)
            limits[limit_key] = max(current, rule.limit) if current is not None and limit_key == "minimum" else (min(current, rule.limit) if current is not None else rule.limit)
        for (parent, child, fk_name), limits in count_limits.items():
            minimum, maximum = limits.get("minimum"), limits.get("maximum")
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError(
                    f"قواعد عدد السجلات متعارضة للعلاقة {child}.{fk_name} → {parent}: الحد الأدنى {minimum} أكبر من الحد الأقصى {maximum}."
                )
        return self


def validate_analysis_payload(payload: object) -> SystemAnalysis:
    """Parse and semantically validate untrusted model output."""
    return SystemAnalysis.model_validate(payload)
