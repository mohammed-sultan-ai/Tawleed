"""Main local generation engine. Completely independent of Streamlit."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from faker import Faker

from .dependency_manager import analyze_dependencies
from .edge_case_engine import EdgeCaseEngine
from .relational_manager import CheckEvaluator, RelationalManager
from .rule_registry import RuleContext, RuleRegistry
from .schema_models import (
    ColumnDef,
    DatabaseSchema,
    DeferredUpdate,
    GenerationConfig,
    GenerationResult,
    TableSchema,
)
from .statistical_generator import StatisticalGenerator
from .semantic_generator import SemanticCoherenceEngine
from .semantic_rules_engine import SemanticRulesEngine


class GenerationError(RuntimeError):
    """Raised when a schema cannot be generated without breaking a constraint."""


class GenerationEngine:
    def __init__(self, schema: DatabaseSchema, config: GenerationConfig) -> None:
        self.schema = schema
        self.config = config
        self.deps = analyze_dependencies(schema)
        self.stats = StatisticalGenerator(config.seed)
        self.fake = Faker(config.locale)
        if config.seed is not None:
            self.fake.seed_instance(config.seed)
        self.registry = RuleRegistry()
        self.semantic = SemanticCoherenceEngine(schema, self.stats, self.fake, config.business_rules)
        self.domain_semantic = SemanticRulesEngine(schema, config.business_rules)
        self.relational = RelationalManager(config, self.stats)
        self.pools: dict[str, list[dict[str, Any]]] = {}
        self.used_unique: dict[str, set[Any]] = {}
        self.warnings: list[str] = list(self.deps.warnings)
        self.deferred_updates: list[DeferredUpdate] = []
        self.evaluators: dict[str, CheckEvaluator] = {
            name: CheckEvaluator([c.expression for c in table.check_constraints])
            for name, table in schema.tables.items()
        }

    def _evaluator_factory(self, table: TableSchema) -> CheckEvaluator:
        return self.evaluators[table.name]

    def _fallback(self, column: ColumnDef) -> Any:
        mapping: dict[Any, Any] = {
            "integer": 0,
            "decimal": 0.0,
            "text": "",
            "unknown": "",
            "boolean": False,
            "date": date.today(),
            "datetime": datetime.now().replace(microsecond=0),
            "time": "00:00:00",
            "blob": b"",
        }
        value = mapping.get(column.kind.value, "")
        if isinstance(value, str) and column.max_length:
            value = value[: column.max_length] or "x"
        return value

    def _coerce_default(self, default_sql: str, column: ColumnDef) -> Any:
        text = default_sql.strip().rstrip(";").strip()
        upper = text.upper()
        if "CURRENT_TIMESTAMP" in upper:
            return datetime.now().replace(microsecond=0)
        if "CURRENT_DATE" in upper:
            return date.today()
        if "CURRENT_TIME" in upper:
            return "00:00:00"
        if upper in ("TRUE", "1"):
            return True
        if upper in ("FALSE", "0"):
            return False
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1].strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
            value = text[1:-1]
            return value[: column.max_length] if column.max_length else value
        try:
            return float(text) if "." in text else int(text)
        except ValueError:
            return text

    def _clip(self, value: Any, column: ColumnDef) -> Any:
        if isinstance(value, str) and column.max_length and len(value) > column.max_length:
            return value[: column.max_length]
        return value

    def _unique_key(self, table: TableSchema, columns: list[str], row: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(str(row.get(name)) for name in columns)

    @staticmethod
    def _primary_key_label(table: TableSchema) -> str:
        columns = table.primary_key.columns if table.primary_key else []
        return f"{table.name}.primary_key:{','.join(columns)}"

    def _unique_ok(self, table: TableSchema, row: dict[str, Any]) -> bool:
        # SQLite UNIQUE indexes permit multiple rows when any indexed value is
        # NULL. Keep the generator's in-memory checks aligned with that rule.
        for column in table.columns:
            if column.unique and column.name in row and row.get(column.name) is not None:
                label = f"{table.name}.{column.name}"
                if self._unique_key(table, [column.name], row) in self.used_unique.get(label, set()):
                    return False

        for constraint in table.unique_constraints:
            if any(row.get(name) is None for name in constraint.columns):
                continue
            label = f"{table.name}.unique:{','.join(constraint.columns)}"
            if self._unique_key(table, constraint.columns, row) in self.used_unique.get(label, set()):
                return False

        # Primary keys are unique even when their columns are not individually
        # marked UNIQUE (notably text and composite primary keys).
        primary_key = table.primary_key.columns if table.primary_key else []
        if primary_key and all(name in row and row.get(name) is not None for name in primary_key):
            label = self._primary_key_label(table)
            if self._unique_key(table, primary_key, row) in self.used_unique.get(label, set()):
                return False
        return True

    def _register_unique(self, table: TableSchema, row: dict[str, Any]) -> None:
        for column in table.columns:
            if column.unique and column.name in row and row.get(column.name) is not None:
                label = f"{table.name}.{column.name}"
                self.used_unique.setdefault(label, set()).add(self._unique_key(table, [column.name], row))

        for constraint in table.unique_constraints:
            if any(row.get(name) is None for name in constraint.columns):
                continue
            label = f"{table.name}.unique:{','.join(constraint.columns)}"
            self.used_unique.setdefault(label, set()).add(self._unique_key(table, constraint.columns, row))

        primary_key = table.primary_key.columns if table.primary_key else []
        if primary_key and all(name in row and row.get(name) is not None for name in primary_key):
            label = self._primary_key_label(table)
            self.used_unique.setdefault(label, set()).add(self._unique_key(table, primary_key, row))

    def _row_ok(self, table: TableSchema, row: dict[str, Any]) -> bool:
        if self.evaluators[table.name].evaluate(row) is False:
            return False
        if not self._unique_ok(table, row):
            return False
        for column in table.columns:
            if not column.nullable and row.get(column.name) is None:
                return False
        domain_issues = self.domain_semantic.validate_row(table, row, self.pools)
        if any(issue.get("severity") == "error" for issue in domain_issues):
            return False
        return True

    def _build_row(self, table: TableSchema, row_index: int, attempt: int) -> tuple[dict[str, Any], bool]:
        row: dict[str, Any] = {}
        parent_rows: dict[str, dict[str, Any]] = {}
        complete = True

        pk_columns = table.primary_key.columns if table.primary_key else []
        if len(pk_columns) == 1:
            pk = table.column(pk_columns[0])
            if pk is not None and pk.kind == "integer":
                row[pk.name] = row_index + 1

        for column in table.columns:
            if column.name in row:
                continue

            if column.foreign_key is not None:
                fk = column.foreign_key
                parent_row = self.relational.choose_parent(table, fk, self.pools, column.name)
                if parent_row is not None:
                    value = parent_row.get(fk.referenced_column)
                    if value is None:
                        raise GenerationError(
                            f"السجل الأب المختار لا يحتوي قيمة مرجعية صالحة في "
                            f"{fk.referenced_table}.{fk.referenced_column}"
                        )
                    row[column.name] = value
                    parent_rows[column.name] = parent_row
                    continue
                if not column.nullable:
                    if self.relational.has_maximum_related_records(table.name, column.name, fk.referenced_table):
                        raise GenerationError(
                            f"لا يمكن إسناد سجل إضافي في {table.name}.{column.name}: وصلت كل السجلات الأبوية إلى الحد الأقصى المرتبط. قلّل عدد سجلات الجدول التابع أو ارفع الحد."
                        )
                    raise GenerationError(
                        f"لا يمكن توليد {table.name}.{column.name}: الجدول الأب '{fk.referenced_table}' غير متوفر بعد"
                    )
                parent_table = self.schema.tables.get(fk.referenced_table)
                if parent_table and parent_table.primary_key and len(parent_table.primary_key.columns) == 1:
                    parent_pk_name = parent_table.primary_key.columns[0]
                    pk_col = parent_table.column(parent_pk_name)
                    child_pk_col = table.column(pk_columns[0]) if len(pk_columns) == 1 else None
                    if (
                        pk_col is not None
                        and pk_col.kind == "integer"
                        and fk.referenced_column == parent_pk_name
                        and child_pk_col is not None
                        and child_pk_col.kind == "integer"
                    ):
                        predicted = row_index + 1
                        self.deferred_updates.append(
                            DeferredUpdate(
                                table=table.name,
                                primary_key_column=pk_columns[0],
                                primary_key_value=row[pk_columns[0]],
                                column=column.name,
                                value=predicted,
                                reason="مفتاح خارجي مؤقت في دورة اعتماد قابلة للمعالجة",
                            )
                        )
                row[column.name] = None
                complete = False
                continue

            value: Any = None
            for local_attempt in range(attempt, attempt + 25):
                ctx = RuleContext(
                    table=table,
                    column=column,
                    schema=self.schema,
                    stats=self.stats,
                    fake=self.fake,
                    partial_row=row,
                    attempt=local_attempt,
                )
                candidate = self.registry.generate(ctx)
                candidate = self.semantic.constrained_candidate(table, column, candidate)
                if candidate is None and not column.nullable:
                    candidate = self._fallback(column)
                candidate = self._clip(candidate, column)
                if column.default and local_attempt % 10 == 0:
                    candidate = self._coerce_default(column.default, column)
                trial = dict(row)
                trial[column.name] = candidate
                if column.kind == "integer" and not isinstance(candidate, int):
                    try:
                        trial[column.name] = int(candidate)
                    except (TypeError, ValueError):
                        pass
                if column.kind == "decimal" and isinstance(candidate, int):
                    trial[column.name] = float(candidate)
                if self.evaluators[table.name].evaluate(trial) is False and column.check_expressions:
                    continue
                value = trial[column.name]
                break
            if value is None and not column.nullable:
                value = self._fallback(column)
            row[column.name] = self._clip(value, column)

        row = self.relational.apply_rules(table.name, row, parent_rows)
        row = self.semantic.cohere_row(table, row, parent_rows)
        row = self.domain_semantic.reconcile_row(table, row, parent_rows, self.pools)
        return row, complete

    def _generate_table(self, table: TableSchema) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for fk in table.foreign_keys:
            minimum_required = self.relational.relationship_minimum_records(
                table.name, fk.column, fk.referenced_table, len(self.pools.get(fk.referenced_table, []))
            )
            if minimum_required > self.config.records_per_table:
                self.warnings.append(
                    f"تعذر ضمان الحد الأدنى لعلاقة {table.name}.{fk.column}: المطلوب {minimum_required} سجل تابع على الأقل، بينما العدد المحدد {self.config.records_per_table}."
                )
            maximum_allowed = self.relational.relationship_maximum_records(
                table.name, fk.column, fk.referenced_table, len(self.pools.get(fk.referenced_table, []))
            )
            if maximum_allowed is not None and self.config.records_per_table > maximum_allowed and not table.column(fk.column).nullable:
                raise GenerationError(
                    f"عدد السجلات المطلوب لجدول {table.name} ({self.config.records_per_table}) يتجاوز السعة القصوى للعلاقة مع {fk.referenced_table} ({maximum_allowed}). قلّل العدد أو ارفع الحد."
                )

        for index in range(self.config.records_per_table):
            chosen: dict[str, Any] | None = None
            for attempt in range(30):
                candidate, _complete = self._build_row(table, index, attempt)
                if self._row_ok(table, candidate):
                    chosen = candidate
                    break
            if chosen is None:
                raise GenerationError(
                    f"تعذّر إنشاء سجل صالح في {table.name} بعد 30 محاولة؛ "
                    "أُوقف التوليد بدلاً من إدراج سجل مخالف ضمن البيانات الصالحة."
                )
            rows.append(chosen)
            self.relational.record_child_row(table.name, chosen)
            self.pools.setdefault(table.name, []).append(chosen)
            self._register_unique(table, chosen)
        return rows

    def generate(self) -> GenerationResult:
        valid: dict[str, list[dict[str, Any]]] = {}
        for table_name in self.deps.order:
            if table_name in self.deps.blocked_tables:
                continue
            valid[table_name] = self._generate_table(self.schema.tables[table_name])

        valid_edge: dict[str, list[dict[str, Any]]] = {}
        invalid: dict[str, list[dict[str, Any]]] = {}
        metadata: list[Any] = []
        if self.config.edge_case_mode:
            relationship_count_rules = self.config.business_rules.get("relationship_counts", [])
            max_constrained_child_tables = {
                rule.get("child_table", "")
                for rule in relationship_count_rules
                if rule.get("maximum") is not None
            }
            min_constrained_parent_tables = {
                rule.get("parent_table", "")
                for rule in relationship_count_rules
                if rule.get("minimum") is not None and int(rule.get("minimum")) > 0
            }
            # A minimum relationship rule applies to every generated parent.
            # Avoid adding parent edge rows after child generation, because no
            # child can reference those late rows without violating the minimum.
            edge_tables_with_cardinality_requirements = (
                max_constrained_child_tables | min_constrained_parent_tables
            )
            engine = EdgeCaseEngine(
                self.schema, valid, self.stats, self.fake, self._evaluator_factory,
                skip_valid_edge_tables=edge_tables_with_cardinality_requirements,
            )
            valid_edge, valid_meta = engine.generate_valid_edge_cases()
            engine.include_valid_edge_records(valid_edge)
            invalid = engine.generate_constraint_violations()
            metadata = valid_meta + engine.violation_metadata
            self.warnings.extend(engine.warnings)

        semantic_warnings = self.semantic.synchronise_datasets(
            valid,
            valid_edge,
            self.deferred_updates,
            row_is_valid=lambda table_name, row: (
                self.evaluators[table_name].evaluate(row) is not False
            ),
        )
        self.warnings.extend(semantic_warnings)
        relation_issues = self.semantic.audit_foreign_keys(
            valid, valid_edge, self.deferred_updates
        )
        if relation_issues:
            preview = "\n".join(relation_issues[:10])
            raise GenerationError(
                "فشل فحص الترابط النهائي للمفاتيح الأجنبية؛ "
                "لن تُعاد بيانات يتيمة على أنها صالحة:\n" + preview
            )

        domain_warnings = self.domain_semantic.synchronise_datasets(
            valid, valid_edge, self.deferred_updates
        )
        self.warnings.extend(domain_warnings)
        domain_issues = self.domain_semantic.audit_datasets(
            valid, valid_edge, self.deferred_updates
        )
        fatal_domain_issues = [item for item in domain_issues if item.get("severity") == "error"]
        self.warnings.extend(
            item["message"] for item in domain_issues if item.get("severity") != "error"
        )
        if fatal_domain_issues:
            preview = "\n".join(
                f"{item.get('dataset')} / {item.get('table')} سجل {item.get('row_index')}: {item.get('message')}"
                for item in fatal_domain_issues[:10]
            )
            raise GenerationError(
                "فشل فحص الاتساق الدلالي النهائي؛ لن تُعاد بيانات متناقضة على أنها صالحة:\n" + preview
            )

        for table_name, rows in list(valid.items()) + list(valid_edge.items()):
            evaluator = self.evaluators[table_name]
            for row_index, row in enumerate(rows, start=1):
                if evaluator.evaluate(row) is False:
                    raise GenerationError(
                        f"أخلّت المزامنة الدلالية بقيد CHECK في "
                        f"{table_name}، السجل {row_index}."
                    )

        return GenerationResult(
            parsed_schema=self.schema,
            config=self.config,
            insertion_order=[name for name in self.deps.order if name not in self.deps.blocked_tables],
            blocked_tables=sorted(self.deps.blocked_tables),
            cycles=self.deps.cycles,
            valid_records=valid,
            valid_edge_records=valid_edge,
            invalid_records=invalid,
            edge_case_metadata=metadata,
            deferred_updates=self.deferred_updates,
            warnings=self.warnings,
        )
