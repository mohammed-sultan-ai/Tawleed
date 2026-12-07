"""Schema-aware, domain-neutral semantic rules for relational synthetic data.

The engine intentionally separates:
- structural facts from SQL schema (types, nullability, FK/PK/UNIQUE/CHECK),
- explicit domain rules supplied by the project owner, and
- a small set of high-confidence, generic inferred rules.

No eval/exec, arbitrary Python expressions, or domain-specific assumptions are used.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable
import re


class SemanticRuleConfigurationError(ValueError):
    """Raised when a semantic rule is invalid or refers to unknown schema objects."""


@dataclass(frozen=True)
class CompiledRule:
    rule_id: str
    rule_type: str
    table: str
    config: dict[str, Any]
    source: str = "explicit"


class SemanticRulesEngine:
    """Reconcile and audit logical relationships beyond SQL's structural constraints.

    Configuration contract (inside GenerationConfig.business_rules)::

        {
          "semantic_rules": {
            "version": 1,
            "enabled": true,
            "mode": "strict",  # strict | warn
            "infer": true,
            "rules": [ ... ]
          }
        }

    Expressions are safe JSON trees, e.g. {"op":"mul","args":[
      {"column":"quantity"},{"column":"unit_price"}]}. Supported rule types
    are documented in README_SEMANTIC_RULES_AR.md.
    """

    SUPPORTED_TYPES = {
        "formula", "comparison", "temporal_order", "range", "requires", "conditional",
        "mutually_exclusive", "copy_from_parent", "parent_consistency", "aggregate", "balanced_group",
        "state_transition", "acyclic_reference", "relationship_count", "non_overlapping_periods",
    }
    OPERATORS = {"eq", "ne", "gt", "gte", "lt", "lte"}
    EXPR_OPS = {
        "add", "sub", "mul", "div", "min", "max", "round", "abs",
        "eq", "ne", "gt", "gte", "lt", "lte", "and", "or", "not",
        "is_null", "not_null", "in", "coalesce",
    }
    TEMPORAL_PAIRS = (
        ("start_date", "end_date"),
        ("start_at", "end_at"),
        ("starts_at", "ends_at"),
        ("check_in_date", "check_out_date"),
        ("check_in", "check_out"),
        ("arrival_date", "departure_date"),
        ("arrival_at", "departure_at"),
        ("hire_date", "termination_date"),
        ("employment_start_date", "employment_end_date"),
        ("valid_from", "valid_to"),
        ("effective_from", "effective_to"),
        ("issue_date", "expiry_date"),
        ("issued_at", "expires_at"),
        ("admission_date", "discharge_date"),
        ("created_at", "updated_at"),
    )
    QUANTITY_NAMES = ("quantity", "qty", "units")
    UNIT_PRICE_NAMES = ("unit_price", "price_each", "price_per_unit", "unit_cost")
    LINE_AMOUNT_NAMES = ("line_total", "line_amount", "extended_amount", "extended_price")
    SUBTOTAL_NAMES = ("subtotal", "items_subtotal", "line_items_total", "items_total")
    AMOUNT_MODIFIER_MARKERS = (
        "discount", "rebate", "promotion", "tax", "vat", "fee", "surcharge", "allowance",
    )

    def __init__(self, schema: Any, business_rules: dict[str, Any] | None = None) -> None:
        self.schema = schema
        self.business_rules = business_rules or {}
        self.options = self.business_rules.get("semantic_rules", {}) or {}
        self.enabled = bool(self.options.get("enabled", True))
        self.mode = str(self.options.get("mode", "strict")).lower()
        if self.mode not in {"strict", "warn"}:
            raise SemanticRuleConfigurationError("semantic_rules.mode must be 'strict' or 'warn'.")
        if int(self.options.get("version", 1)) != 1:
            raise SemanticRuleConfigurationError("Unsupported semantic_rules configuration version.")
        self.infer = bool(self.options.get("infer", True))
        self._protected = self._protected_targets()
        explicit = self.options.get("rules", []) or []
        if not isinstance(explicit, list):
            raise SemanticRuleConfigurationError("semantic_rules.rules must be a list.")
        if len(explicit) > 500:
            raise SemanticRuleConfigurationError("semantic_rules.rules exceeds the 500-rule safety limit.")
        self.rules: list[CompiledRule] = []
        seen: set[str] = set()
        for index, raw in enumerate(explicit, start=1):
            if not isinstance(raw, dict):
                raise SemanticRuleConfigurationError(f"Rule #{index} must be an object.")
            rule = self._compile_rule(raw, source="explicit", fallback_id=f"rule_{index}")
            if rule.rule_id in seen:
                raise SemanticRuleConfigurationError(f"Duplicate semantic rule id: {rule.rule_id}")
            seen.add(rule.rule_id)
            self.rules.append(rule)
        if self.infer:
            explicit_signatures = {self._rule_signature(rule.rule_type, rule.table, rule.config) for rule in self.rules}
            for raw in self._infer_rules():
                signature = self._rule_signature(str(raw.get("type", "")), str(raw.get("table", "")), raw)
                if signature in explicit_signatures:
                    continue
                rule = self._compile_rule(raw, source="inferred", fallback_id="inferred")
                if rule.rule_id not in seen:
                    seen.add(rule.rule_id)
                    self.rules.append(rule)

    @staticmethod
    def _rule_signature(rule_type: str, table: str, config: dict[str, Any]) -> tuple[Any, ...]:
        if rule_type in {"formula", "aggregate", "copy_from_parent"}:
            return rule_type, table, config.get("target")
        if rule_type == "temporal_order":
            return rule_type, table, config.get("earlier"), config.get("later")
        return rule_type, table, config.get("id")

    @staticmethod
    def _norm(value: Any) -> str:
        return re.sub(r"[^a-z0-9]+", "_", str(value).casefold()).strip("_")

    def _protected_targets(self) -> set[tuple[str, str]]:
        protected: set[tuple[str, str]] = set()
        for group in ("date_follows_parent", "date_before_parent", "copy_from_parent"):
            for rule in self.business_rules.get(group, []) or []:
                if rule.get("table") and rule.get("column"):
                    protected.add((self._norm(rule["table"]), self._norm(rule["column"])))
        return protected

    def _table(self, table_name: str) -> Any:
        table = getattr(self.schema, "tables", {}).get(table_name)
        if table is None:
            raise SemanticRuleConfigurationError(f"Unknown table in semantic rule: {table_name}")
        return table

    @staticmethod
    def _columns(table: Any) -> set[str]:
        return {str(getattr(column, "name", "")) for column in (getattr(table, "columns", []) or [])}

    def _require_column(self, table: Any, name: str, rule_id: str) -> None:
        if name not in self._columns(table):
            raise SemanticRuleConfigurationError(
                f"Rule '{rule_id}' refers to missing column {table.name}.{name}."
            )

    @staticmethod
    def _kind_name(column: Any) -> str:
        kind = getattr(column, "kind", "")
        return str(getattr(kind, "value", kind)).lower()

    def _validate_numeric_column(self, table: Any, name: str, rule_id: str) -> None:
        column = next((item for item in table.columns if item.name == name), None)
        if column is None:
            self._require_column(table, name, rule_id)
            return
        kind = self._kind_name(column)
        if kind and kind not in {"integer", "decimal", "float", "numeric", "real", "unknown"}:
            raise SemanticRuleConfigurationError(
                f"Rule '{rule_id}' expects a numeric column but {table.name}.{name} is {kind}."
            )

    def _validate_nonnegative_number(self, value: Any, label: str, rule_id: str) -> None:
        if value is None:
            return
        number = self._decimal(value)
        if number is None or number < 0:
            raise SemanticRuleConfigurationError(
                f"Rule '{rule_id}' {label} must be a non-negative number."
            )

    def _validate_scale_and_tolerance(self, raw: dict[str, Any], rule_id: str) -> None:
        if "scale" in raw:
            scale = raw["scale"]
            if isinstance(scale, bool) or not isinstance(scale, int) or not 0 <= scale <= 12:
                raise SemanticRuleConfigurationError(
                    f"Rule '{rule_id}' scale must be an integer from 0 to 12."
                )
        self._validate_nonnegative_number(raw.get("tolerance"), "tolerance", rule_id)

    def _compile_rule(self, raw: dict[str, Any], source: str, fallback_id: str) -> CompiledRule:
        rule_type = str(raw.get("type", "")).strip().lower()
        rule_id = str(raw.get("id") or fallback_id)
        table_name = str(raw.get("table", "")).strip()
        if rule_type not in self.SUPPORTED_TYPES:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' has unsupported type '{rule_type}'.")
        table = self._table(table_name)
        severity = raw.get("severity")
        if severity is not None and str(severity).lower() not in {"error", "warning", "info"}:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' has invalid severity '{severity}'.")
        if raw.get("repair") not in (None, "derive"):
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' has unsupported repair mode; use 'derive' or omit it.")
        repairable_types = {"formula", "aggregate", "balanced_group", "copy_from_parent", "parent_consistency", "temporal_order", "non_overlapping_periods"}
        if raw.get("repair") == "derive" and rule_type not in repairable_types:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' does not support automatic derivation.")
        strategy = raw.get("repair_strategy")
        if strategy is not None and rule_type not in {"temporal_order", "non_overlapping_periods"}:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' repair_strategy is not supported for {rule_type}.")
        allowed_strategies = {
            "temporal_order": {None, "set_later_to_earlier"},
            "non_overlapping_periods": {None, "shift_after_last"},
        }
        if strategy not in allowed_strategies.get(rule_type, {None}):
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' has an unsupported repair_strategy.")
        if strategy is not None and raw.get("repair") != "derive":
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' repair_strategy requires repair='derive'.")
        self._validate_scale_and_tolerance(raw, rule_id)
        required: dict[str, tuple[str, ...]] = {
            "formula": ("target",),
            "comparison": ("left", "right", "operator"),
            "temporal_order": ("earlier", "later"),
            "range": ("column",),
            "requires": ("when", "columns"),
            "conditional": ("when", "assert"),
            "mutually_exclusive": ("columns",),
            "copy_from_parent": ("target", "via_fk", "parent_column"),
            "parent_consistency": ("via_fk", "parent_column", "other_via_fk", "other_parent_column"),
            "non_overlapping_periods": ("group_by", "start", "end"),
            "aggregate": ("target", "child_table", "via_fk", "operation"),
            "balanced_group": ("child_table", "via_fk", "left_sum", "right_sum"),
            "state_transition": ("from_column", "to_column", "allowed"),
            "acyclic_reference": ("via_fk", "primary_key"),
            "relationship_count": ("child_table", "via_fk"),
        }
        missing = [key for key in required[rule_type] if key not in raw]
        if missing:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' is missing: {', '.join(missing)}")
        for key in ("target", "column", "left", "right", "earlier", "later", "from_column", "to_column", "primary_key", "via_fk", "other_via_fk"):
            value = raw.get(key)
            if isinstance(value, str) and value:
                self._require_column(table, value, rule_id)
        for key in ("columns",):
            if key in raw:
                if not isinstance(raw[key], list) or not raw[key]:
                    raise SemanticRuleConfigurationError(f"Rule '{rule_id}.{key}' must be a non-empty list.")
                for name in raw[key]:
                    self._require_column(table, str(name), rule_id)
        if "operator" in raw and raw["operator"] not in self.OPERATORS:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' has an unsupported comparison operator.")
        if rule_type == "range":
            self._validate_numeric_column(table, str(raw["column"]), rule_id)
            if raw.get("minimum") is None and raw.get("maximum") is None:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' needs minimum or maximum.")
            for key in ("minimum", "maximum"):
                if key in raw and raw[key] is not None and self._decimal(raw[key]) is None:
                    raise SemanticRuleConfigurationError(f"Rule '{rule_id}' {key} must be numeric.")
            minimum, maximum = self._decimal(raw.get("minimum")), self._decimal(raw.get("maximum"))
            if minimum is not None and maximum is not None and minimum > maximum:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' has minimum greater than maximum.")
        if rule_type == "mutually_exclusive":
            maximum_populated = int(raw.get("maximum_populated", 1))
            if maximum_populated < 0 or maximum_populated > len(raw["columns"]):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' has invalid maximum_populated.")
        if rule_type == "state_transition":
            allowed = raw.get("allowed")
            if not isinstance(allowed, dict) or any(not isinstance(values, list) for values in allowed.values()):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' allowed must map states to lists of next states.")
        if rule_type == "relationship_count":
            minimum, maximum = raw.get("minimum"), raw.get("maximum")
            for label, value in (("minimum", minimum), ("maximum", maximum)):
                if value is not None:
                    if isinstance(value, bool) or self._decimal(value) is None or self._decimal(value) < 0 or self._decimal(value) != self._decimal(value).to_integral_value():
                        raise SemanticRuleConfigurationError(f"Rule '{rule_id}' {label} must be a non-negative integer.")
            if minimum is not None and maximum is not None and int(minimum) > int(maximum):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' minimum cannot exceed maximum.")
        if rule_type == "formula":
            if "expression" not in raw:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' requires an expression tree.")
            self._validate_expression(raw["expression"], table, rule_id)
        if rule_type in {"requires", "conditional"}:
            self._validate_expression(raw["when"], table, rule_id)
        if rule_type == "conditional":
            self._validate_expression(raw["assert"], table, rule_id)
        if rule_type == "aggregate":
            child = self._table(str(raw["child_table"]))
            self._require_column(child, str(raw["via_fk"]), rule_id)
            fk_column = next(c for c in child.columns if c.name == raw["via_fk"])
            fk = getattr(fk_column, "foreign_key", None)
            if fk is None or getattr(fk, "referenced_table", None) != table_name or not getattr(fk, "referenced_column", ""):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' via_fk must reference a key column in {table_name}.")
            op = str(raw["operation"]).lower()
            if op not in {"sum", "count", "avg", "min", "max"}:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' has invalid aggregate operation '{op}'.")
            if op != "count":
                value_column = str(raw.get("value_column", ""))
                self._require_column(child, value_column, rule_id)
                self._validate_numeric_column(child, value_column, rule_id)
            self._validate_numeric_column(table, str(raw["target"]), rule_id)
        if rule_type == "balanced_group":
            child = self._table(str(raw["child_table"]))
            self._require_column(child, str(raw["via_fk"]), rule_id)
            fk_column = next(c for c in child.columns if c.name == raw["via_fk"])
            fk = getattr(fk_column, "foreign_key", None)
            if fk is None or getattr(fk, "referenced_table", None) != table_name or not getattr(fk, "referenced_column", ""):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' via_fk must reference a key column in {table_name}.")
            self._require_column(child, str(raw["left_sum"]), rule_id)
            self._require_column(child, str(raw["right_sum"]), rule_id)
            self._validate_numeric_column(child, str(raw["left_sum"]), rule_id)
            self._validate_numeric_column(child, str(raw["right_sum"]), rule_id)
            self._validate_nonnegative_number(raw.get("minimum_value"), "minimum_value", rule_id)
        if rule_type == "acyclic_reference":
            fk_col = next((c for c in table.columns if c.name == raw["via_fk"]), None)
            fk = getattr(fk_col, "foreign_key", None) if fk_col else None
            if fk is None or getattr(fk, "referenced_table", None) != table_name or not getattr(fk, "referenced_column", ""):
                raise SemanticRuleConfigurationError(
                    f"Rule '{rule_id}' requires {table_name}.{raw['via_fk']} to reference a key in {table_name}."
                )
            primary_key = getattr(getattr(table, "primary_key", None), "columns", []) or []
            if raw["primary_key"] not in primary_key:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' primary_key must be part of {table_name}'s primary key.")
        if rule_type == "copy_from_parent":
            fk_col = next((c for c in table.columns if c.name == raw["via_fk"]), None)
            if fk_col is None or getattr(fk_col, "foreign_key", None) is None or not getattr(fk_col.foreign_key, "referenced_column", ""):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' via_fk is not a resolvable foreign key.")
            parent_table = self._table(str(fk_col.foreign_key.referenced_table))
            self._require_column(parent_table, str(raw["parent_column"]), rule_id)
        if rule_type == "parent_consistency":
            if raw["via_fk"] == raw["other_via_fk"]:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' must compare two different foreign keys.")
            fk_columns = {}
            for fk_name in (raw["via_fk"], raw["other_via_fk"]):
                child_column = next((c for c in table.columns if c.name == fk_name), None)
                fk = getattr(child_column, "foreign_key", None) if child_column else None
                if fk is None or not getattr(fk, "referenced_column", ""):
                    raise SemanticRuleConfigurationError(f"Rule '{rule_id}' expects {table_name}.{fk_name} to be a resolvable foreign key.")
                parent_table = self._table(str(fk.referenced_table))
                parent_column = raw["parent_column"] if fk_name == raw["via_fk"] else raw["other_parent_column"]
                self._require_column(parent_table, str(parent_column), rule_id)
                fk_columns[fk_name] = fk
            canonical_fk = raw.get("canonical_via_fk")
            if raw.get("repair") == "derive":
                if canonical_fk not in {raw["via_fk"], raw["other_via_fk"]}:
                    raise SemanticRuleConfigurationError(
                        f"Rule '{rule_id}' repair requires canonical_via_fk to name one of its two foreign keys."
                    )
                target_fk_name = raw["other_via_fk"] if canonical_fk == raw["via_fk"] else raw["via_fk"]
                source_fk_name = canonical_fk
                source_fk = fk_columns[source_fk_name]
                target_fk = fk_columns[target_fk_name]
                source_parent = self._table(str(source_fk.referenced_table))
                source_parent_column = raw["parent_column"] if source_fk_name == raw["via_fk"] else raw["other_parent_column"]
                source_link_column = next(
                    (column for column in source_parent.columns if column.name == str(source_parent_column)),
                    None,
                )
                source_link_fk = getattr(source_link_column, "foreign_key", None) if source_link_column else None
                if (
                    source_link_fk is None
                    or source_link_fk.referenced_table != target_fk.referenced_table
                    or source_link_fk.referenced_column != target_fk.referenced_column
                ):
                    raise SemanticRuleConfigurationError(
                        f"Rule '{rule_id}' can derive the target FK only when the canonical parent's source column itself references the target parent key."
                    )
                target_fk_column = next(c for c in table.columns if c.name == target_fk_name)
                if getattr(target_fk_column, "is_primary_key", False) or getattr(target_fk_column, "unique", False):
                    raise SemanticRuleConfigurationError(
                        f"Rule '{rule_id}' cannot derive a primary-key or UNIQUE foreign-key column."
                    )
        if rule_type == "non_overlapping_periods":
            self._require_column(table, str(raw["start"]), rule_id)
            self._require_column(table, str(raw["end"]), rule_id)
            if raw["start"] == raw["end"]:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' start and end columns must differ.")
            if not isinstance(raw["group_by"], list) or not raw["group_by"]:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' group_by must be a non-empty list.")
            if len(set(raw["group_by"])) != len(raw["group_by"]):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' group_by cannot contain duplicate columns.")
            for group_column in raw["group_by"]:
                self._require_column(table, str(group_column), rule_id)
            if "allow_touching" in raw and not isinstance(raw["allow_touching"], bool):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' allow_touching must be a boolean.")
            if raw.get("repair") == "derive":
                if raw.get("repair_strategy") != "shift_after_last":
                    raise SemanticRuleConfigurationError(f"Rule '{rule_id}' requires repair_strategy='shift_after_last' for derivation.")
                if raw.get("allow_touching", True) is False:
                    raise SemanticRuleConfigurationError(
                        f"Rule '{rule_id}' cannot safely derive a non-touching schedule without an explicit domain-specific gap policy."
                    )
        if rule_type == "relationship_count":
            child = self._table(str(raw["child_table"]))
            self._require_column(child, str(raw["via_fk"]), rule_id)
            fk_column = next(c for c in child.columns if c.name == raw["via_fk"])
            fk = getattr(fk_column, "foreign_key", None)
            if fk is None or getattr(fk, "referenced_table", None) != table_name or not getattr(fk, "referenced_column", ""):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' via_fk must reference a key column in {table_name}.")
            if raw.get("minimum") is None and raw.get("maximum") is None:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' needs minimum or maximum.")
        if raw.get("repair") == "derive" and rule_type != "parent_consistency":
            repair_targets: list[tuple[Any, str]] = []
            if rule_type in {"formula", "aggregate", "copy_from_parent"}:
                repair_targets.append((table, str(raw["target"])))
            elif rule_type == "temporal_order":
                repair_targets.append((table, str(raw["later"])))
            elif rule_type == "non_overlapping_periods":
                repair_targets.extend(((table, str(raw["start"])), (table, str(raw["end"]))))
            elif rule_type == "balanced_group":
                repair_targets.append((self._table(str(raw["child_table"])), str(raw["right_sum"])))
            for target_table, target_column in repair_targets:
                if not self._is_mutable(target_table, target_column):
                    raise SemanticRuleConfigurationError(
                        f"Rule '{rule_id}' cannot derive {target_table.name}.{target_column}: "
                        "the target is a primary key, UNIQUE, foreign key, or protected by another business rule."
                    )
        return CompiledRule(rule_id, rule_type, table_name, dict(raw), source)

    def _validate_expression(self, node: Any, table: Any, rule_id: str, depth: int = 0, budget: list[int] | None = None) -> None:
        if budget is None:
            budget = [0]
        budget[0] += 1
        if depth > 32 or budget[0] > 256:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' expression exceeds the safety complexity limit.")
        if isinstance(node, (str, int, float, bool)) or node is None:
            return
        if not isinstance(node, dict):
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' expression nodes must be objects or literals.")
        if "column" in node:
            if set(node) != {"column"} or not isinstance(node["column"], str) or not node["column"]:
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' column nodes must contain one non-empty string column name.")
            self._require_column(table, node["column"], rule_id)
            return
        if "literal" in node:
            if set(node) != {"literal"} or not isinstance(node["literal"], (str, int, float, bool, type(None))):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' literal nodes must contain one scalar value.")
            if isinstance(node["literal"], float) and (node["literal"] != node["literal"] or abs(node["literal"]) == float("inf")):
                raise SemanticRuleConfigurationError(f"Rule '{rule_id}' literal numbers must be finite.")
            return
        if set(node) - {"op", "args"} or "op" not in node:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' expression nodes may contain only op and args.")
        op = str(node.get("op", "")).lower()
        if op not in self.EXPR_OPS:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' expression uses unsupported op '{op}'.")
        args = node.get("args", [])
        if not isinstance(args, list):
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' expression args must be a list.")
        arities = {"add": (2, 100), "sub": (2, 2), "mul": (2, 100), "div": (2, 2),
                   "min": (1, 100), "max": (1, 100), "round": (1, 2), "abs": (1, 1),
                   "eq": (2, 2), "ne": (2, 2), "gt": (2, 2), "gte": (2, 2), "lt": (2, 2), "lte": (2, 2),
                   "and": (1, 100), "or": (1, 100), "not": (1, 1), "is_null": (1, 1), "not_null": (1, 1),
                   "in": (2, 100), "coalesce": (1, 100)}
        low, high = arities.get(op, (0, 0))
        if not low <= len(args) <= high:
            raise SemanticRuleConfigurationError(f"Rule '{rule_id}' op '{op}' has invalid argument count.")
        for child in args:
            self._validate_expression(child, table, rule_id, depth + 1, budget)

    def _infer_rules(self) -> list[dict[str, Any]]:
        """Infer only deterministic, conventional patterns; never infer domain causality."""
        inferred: list[dict[str, Any]] = []
        for table_name, table in self.schema.tables.items():
            names = self._columns(table)
            normalized = {self._norm(name): name for name in names}
            for start_alias, end_alias in self.TEMPORAL_PAIRS:
                if start_alias in normalized and end_alias in normalized:
                    inferred.append({
                        "id": f"inferred:{table_name}:time:{start_alias}:{end_alias}",
                        "type": "temporal_order", "table": table_name,
                        "earlier": normalized[start_alias], "later": normalized[end_alias],
                        "severity": "warning", "source": "inferred",
                    })
            quantity = self._one_alias(normalized, self.QUANTITY_NAMES)
            price = self._one_alias(normalized, self.UNIT_PRICE_NAMES)
            amount = self._one_alias(normalized, self.LINE_AMOUNT_NAMES)
            modifier_columns = [
                self._norm(name) for name in names
                if any(marker in self._norm(name) for marker in self.AMOUNT_MODIFIER_MARKERS)
            ]
            if quantity and price and amount and not modifier_columns:
                inferred.append({
                    "id": f"inferred:{table_name}:line_amount:{amount}",
                    "type": "formula", "table": table_name, "target": amount,
                    "expression": {"op": "mul", "args": [{"column": quantity}, {"column": price}]},
                    "scale": 2, "tolerance": "0.01", "repair": "derive", "severity": "warning",
                    "source": "inferred",
                })
        # Parent subtotal inference is restricted to exact subtotal aliases and a
        # single unambiguous child FK + line amount column.
        for parent_name, parent in self.schema.tables.items():
            parent_names = {self._norm(n): n for n in self._columns(parent)}
            target = self._one_alias(parent_names, self.SUBTOTAL_NAMES)
            if not target:
                continue
            candidates: list[tuple[str, str]] = []
            for child_name, child in self.schema.tables.items():
                for fk in getattr(child, "foreign_keys", []) or []:
                    if getattr(fk, "referenced_table", None) == parent_name:
                        child_names = self._columns(child)
                        child_modifiers = [
                            self._norm(name) for name in child_names
                            if any(marker in self._norm(name) for marker in self.AMOUNT_MODIFIER_MARKERS)
                        ]
                        line_amount = self._one_alias(
                            {self._norm(n): n for n in child_names}, self.LINE_AMOUNT_NAMES
                        )
                        if line_amount and not child_modifiers:
                            candidates.append((child_name, fk.column))
            if len(candidates) == 1:
                child_name, fk_column = candidates[0]
                child = self.schema.tables[child_name]
                amount_col = self._one_alias(
                    {self._norm(n): n for n in self._columns(child)}, self.LINE_AMOUNT_NAMES
                )
                inferred.append({
                    "id": f"inferred:{parent_name}:subtotal:{target}",
                    "type": "aggregate", "table": parent_name, "target": target,
                    "child_table": child_name, "via_fk": fk_column,
                    "operation": "sum", "value_column": amount_col,
                    "repair": "derive", "scale": 2, "tolerance": "0.01",
                    "severity": "warning", "source": "inferred",
                })
        return inferred

    @staticmethod
    def _one_alias(mapping: dict[str, str], aliases: Iterable[str]) -> str | None:
        found = [mapping[name] for name in aliases if name in mapping]
        return found[0] if len(found) == 1 else None

    @staticmethod
    def _decimal(value: Any) -> Decimal | None:
        if value is None or isinstance(value, bool):
            return None
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            return None

    @staticmethod
    def _temporal(value: Any) -> date | datetime | time | None:
        if isinstance(value, (date, datetime, time)):
            return value
        if not isinstance(value, str) or not value.strip():
            return None
        raw = value.strip()
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            pass
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            pass
        try:
            return time.fromisoformat(raw)
        except ValueError:
            return None

    def _eval(self, node: Any, row: dict[str, Any]) -> Any:
        if isinstance(node, (str, int, float, bool)) or node is None:
            return node
        if "column" in node:
            return row.get(node["column"])
        if "literal" in node:
            return node["literal"]
        op = str(node["op"]).lower()
        args = [self._eval(item, row) for item in node.get("args", [])]
        if op == "coalesce":
            return next((v for v in args if v is not None), None)
        if op == "is_null":
            return args[0] is None
        if op == "not_null":
            return args[0] is not None
        if op == "not":
            return None if args[0] is None else not bool(args[0])
        if op == "and":
            if False in args:
                return False
            return None if any(value is None for value in args) else True
        if op == "or":
            if True in args:
                return True
            return None if any(value is None for value in args) else False
        if op == "in":
            return len(args) >= 2 and args[0] in args[1:]
        if len(args) < 2 and op not in {"abs", "round"}:
            return None
        if op in {"add", "sub", "mul", "div", "min", "max", "abs", "round"}:
            values = [self._decimal(v) for v in args]
            if any(v is None for v in values):
                return None
            try:
                if op == "add": return sum(values, Decimal("0"))
                if op == "sub": return values[0] - values[1]
                if op == "mul": return values[0] * values[1]
                if op == "div": return values[0] / values[1] if values[1] else None
                if op == "min": return min(values)
                if op == "max": return max(values)
                if op == "abs": return abs(values[0])
                if op == "round":
                    places = int(values[1]) if len(values) > 1 else 0
                    quantum = Decimal("1").scaleb(-places)
                    return values[0].quantize(quantum, rounding=ROUND_HALF_UP)
            except (ArithmeticError, InvalidOperation):
                return None
        if op in self.OPERATORS:
            left, right = args[:2]
            return self._compare(left, right, op)
        return None

    def _compare(self, left: Any, right: Any, operator: str) -> bool | None:
        if left is None or right is None:
            return None
        left_temporal = self._temporal(left) if isinstance(left, str) else left
        right_temporal = self._temporal(right) if isinstance(right, str) else right
        if isinstance(left_temporal, (date, datetime, time)) and isinstance(right_temporal, (date, datetime, time)):
            left, right = left_temporal, right_temporal
            if isinstance(left, datetime) and isinstance(right, date) and not isinstance(right, datetime):
                right = datetime.combine(right, time.min)
            elif isinstance(right, datetime) and isinstance(left, date) and not isinstance(left, datetime):
                left = datetime.combine(left, time.min)
        else:
            left_n, right_n = self._decimal(left), self._decimal(right)
            if left_n is not None and right_n is not None:
                left, right = left_n, right_n
        try:
            return {
                "eq": lambda: left == right,
                "ne": lambda: left != right,
                "gt": lambda: left > right,
                "gte": lambda: left >= right,
                "lt": lambda: left < right,
                "lte": lambda: left <= right,
            }[operator]()
        except (TypeError, KeyError):
            return None

    def _is_mutable(self, table: Any, column_name: str) -> bool:
        column = next((c for c in table.columns if c.name == column_name), None)
        if column is None:
            return False
        if getattr(column, "is_primary_key", False) or getattr(column, "unique", False):
            return False
        if getattr(column, "foreign_key", None) is not None:
            return False
        if (self._norm(table.name), self._norm(column_name)) in self._protected:
            return False
        return True

    def _issue(self, rule: CompiledRule, column: str, message: str, dataset: str | None = None, row_index: int | None = None) -> dict[str, Any]:
        severity = str(rule.config.get("severity", "error" if self.mode == "strict" else "warning")).lower()
        if severity not in {"error", "warning", "info"}:
            severity = "error" if self.mode == "strict" else "warning"
        return {
            "rule": rule.rule_id,
            "rule_type": rule.rule_type,
            "source": rule.source,
            "severity": severity,
            "table": rule.table,
            "column": column,
            "dataset": dataset,
            "row_index": row_index,
            "message": message,
        }

    def reconcile_row(self, table: Any, row: dict[str, Any], parent_rows: dict[str, dict[str, Any]] | None = None, pools: dict[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
        """Apply only configured deterministic repairs to a generated row."""
        if not self.enabled:
            return row
        result = dict(row)
        for rule in self.rules:
            if rule.table != table.name:
                continue
            cfg = rule.config
            if cfg.get("repair") != "derive":
                continue
            if rule.rule_type == "formula":
                target = cfg["target"]
                if not self._is_mutable(table, target):
                    continue
                value = self._eval(cfg["expression"], result)
                if value is not None:
                    result[target] = self._coerce_target(table, target, value, cfg)
            elif rule.rule_type == "copy_from_parent":
                target = cfg["target"]
                if not self._is_mutable(table, target):
                    continue
                parent = (parent_rows or {}).get(cfg["via_fk"])
                if parent is None:
                    parent = self._find_parent(table, result, cfg["via_fk"], pools or {})
                if parent is not None:
                    # NULL is a real value in the referenced row, not a reason
                    # to leave a stale synthetic copy in the child row.
                    result[target] = parent.get(cfg["parent_column"])
            elif rule.rule_type == "parent_consistency" and cfg.get("canonical_via_fk"):
                canonical_fk = cfg["canonical_via_fk"]
                target_fk = cfg["other_via_fk"] if canonical_fk == cfg["via_fk"] else cfg["via_fk"]
                source_column = cfg["parent_column"] if canonical_fk == cfg["via_fk"] else cfg["other_parent_column"]
                canonical_parent = (parent_rows or {}).get(canonical_fk) or self._find_parent(table, result, canonical_fk, pools or {})
                target_column = next((c for c in table.columns if c.name == target_fk), None)
                if canonical_parent is not None and target_column is not None:
                    value = canonical_parent.get(source_column)
                    target_fk_def = getattr(target_column, "foreign_key", None)
                    target_pool = (pools or {}).get(getattr(target_fk_def, "referenced_table", ""), [])
                    target_exists = any(
                        parent.get(getattr(target_fk_def, "referenced_column", "")) == value
                        for parent in target_pool
                    ) if target_fk_def is not None and value is not None else False
                    if target_exists and not getattr(target_column, "unique", False) and not getattr(target_column, "is_primary_key", False):
                        result[target_fk] = value
            elif rule.rule_type == "non_overlapping_periods" and cfg.get("repair_strategy") == "shift_after_last":
                group_key = tuple(result.get(name) for name in cfg["group_by"])
                if any(value is None for value in group_key):
                    continue
                start_raw, end_raw = result.get(cfg["start"]), result.get(cfg["end"])
                start_value, end_value = self._temporal(start_raw), self._temporal(end_raw)
                if start_value is None or end_value is None:
                    continue
                try:
                    if isinstance(start_value, date) and not isinstance(start_value, datetime) and isinstance(end_value, datetime):
                        start_value = datetime.combine(start_value, time.min)
                    elif isinstance(end_value, date) and not isinstance(end_value, datetime) and isinstance(start_value, datetime):
                        end_value = datetime.combine(end_value, time.min)
                    duration = end_value - start_value
                except TypeError:
                    continue
                if not isinstance(duration, timedelta) or duration < timedelta(0):
                    continue
                existing_ends: list[Any] = []
                overlap = False
                primary_key = getattr(getattr(table, "primary_key", None), "columns", []) or []
                for existing in (pools or {}).get(table.name, []):
                    if primary_key and all(result.get(key) is not None for key in primary_key) and all(
                        result.get(key) == existing.get(key) for key in primary_key
                    ):
                        continue
                    if tuple(existing.get(name) for name in cfg["group_by"]) != group_key:
                        continue
                    existing_start = self._temporal(existing.get(cfg["start"]))
                    existing_end = self._temporal(existing.get(cfg["end"]))
                    if existing_start is None or existing_end is None:
                        continue
                    if isinstance(existing_start, date) and not isinstance(existing_start, datetime) and isinstance(start_value, datetime):
                        existing_start = datetime.combine(existing_start, time.min)
                    if isinstance(existing_end, date) and not isinstance(existing_end, datetime) and isinstance(start_value, datetime):
                        existing_end = datetime.combine(existing_end, time.min)
                    first = self._compare(start_value, existing_end, "lt")
                    second = self._compare(existing_start, end_value, "lt")
                    if first is None or second is None:
                        overlap = False
                        existing_ends = []
                        break
                    if first and second:
                        overlap = True
                    existing_ends.append(existing_end)
                if overlap and existing_ends:
                    latest_end = existing_ends[0]
                    comparable = True
                    for candidate_end in existing_ends[1:]:
                        comparison = self._compare(candidate_end, latest_end, "gt")
                        if comparison is None:
                            comparable = False
                            break
                        if comparison:
                            latest_end = candidate_end
                    if comparable:
                        try:
                            shifted_end = latest_end + duration
                        except TypeError:
                            continue
                        result[cfg["start"]] = self._restore_temporal(start_raw, latest_end)
                        result[cfg["end"]] = self._restore_temporal(end_raw, shifted_end)
            elif rule.rule_type == "temporal_order" and cfg.get("repair_strategy") == "set_later_to_earlier":
                earlier, later = cfg["earlier"], cfg["later"]
                if self._is_mutable(table, later):
                    left, right = self._temporal(result.get(earlier)), self._temporal(result.get(later))
                    if left is not None and right is not None and self._compare(right, left, "lt"):
                        result[later] = self._restore_temporal(row.get(later), left)
        return result

    @staticmethod
    def _restore_temporal(original: Any, value: Any) -> Any:
        if isinstance(original, str) and hasattr(value, "isoformat"):
            return value.isoformat()
        if isinstance(original, datetime) and isinstance(value, date) and not isinstance(value, datetime):
            return datetime.combine(value, time.min)
        if isinstance(original, date) and not isinstance(original, datetime) and isinstance(value, datetime):
            return value.date()
        return value

    def _coerce_target(self, table: Any, target: str, value: Any, cfg: dict[str, Any]) -> Any:
        column = next(c for c in table.columns if c.name == target)
        number = self._decimal(value)
        if number is None:
            return value
        scale = cfg.get("scale")
        if scale is not None:
            quantum = Decimal("1").scaleb(-int(scale))
            number = number.quantize(quantum, rounding=ROUND_HALF_UP)
        kind = str(getattr(getattr(column, "kind", None), "value", getattr(column, "kind", ""))).lower()
        if kind == "integer":
            if number == number.to_integral_value():
                return int(number)
            return value
        if kind in {"decimal", "float", "numeric", "real"}:
            return float(number)
        return float(number) if number != number.to_integral_value() else int(number)

    def _find_parent(self, table: Any, row: dict[str, Any], fk_name: str, pools: dict[str, list[dict[str, Any]]]) -> dict[str, Any] | None:
        column = next((c for c in table.columns if c.name == fk_name), None)
        fk = getattr(column, "foreign_key", None) if column else None
        if fk is None:
            return None
        value = row.get(fk_name)
        return next((r for r in pools.get(fk.referenced_table, []) if r.get(fk.referenced_column) == value), None)

    def validate_row(self, table: Any, row: dict[str, Any], pools: dict[str, list[dict[str, Any]]] | None = None, parent_rows: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        pools = pools or {}
        issues: list[dict[str, Any]] = []
        for rule in self.rules:
            if rule.table != table.name or rule.rule_type in {"aggregate", "balanced_group", "acyclic_reference", "relationship_count"}:
                continue
            cfg = rule.config
            column = str(cfg.get("target") or cfg.get("column") or cfg.get("later") or cfg.get("to_column") or "")
            message: str | None = None
            if rule.rule_type == "formula":
                expected = self._eval(cfg["expression"], row)
                actual_raw = row.get(cfg["target"])
                actual = self._decimal(actual_raw)
                expected_d = self._decimal(expected)
                tolerance = self._decimal(cfg.get("tolerance", 0)) or Decimal("0")
                if expected is not None:
                    if expected_d is not None:
                        if actual is None or abs(actual - expected_d) > tolerance:
                            message = f"{cfg['target']}={actual_raw!r} لا يطابق القيمة المحسوبة {expected_d}."
                    elif actual_raw != expected:
                        message = f"{cfg['target']}={actual_raw!r} لا يطابق القيمة المحسوبة {expected!r}."
            elif rule.rule_type == "comparison":
                passed = self._compare(row.get(cfg["left"]), row.get(cfg["right"]), cfg["operator"])
                if passed is False:
                    message = f"العلاقة {cfg['left']} {cfg['operator']} {cfg['right']} غير متحققة."
            elif rule.rule_type == "temporal_order":
                earlier_raw, later_raw = row.get(cfg["earlier"]), row.get(cfg["later"])
                left, right = self._temporal(earlier_raw), self._temporal(later_raw)
                if earlier_raw is not None and later_raw is not None and (left is None or right is None):
                    message = f"تعذر تفسير {cfg['earlier']} أو {cfg['later']} كتاريخ/وقت صالح."
                elif left is not None and right is not None:
                    passed = self._compare(right, left, "gte" if cfg.get("allow_equal", True) else "gt")
                    if passed is False:
                        message = f"{cfg['later']} يسبق {cfg['earlier']} في التسلسل الزمني."
                    elif passed is None:
                        message = f"تعذرت مقارنة {cfg['earlier']} و{cfg['later']}؛ تحقق من المناطق الزمنية وصيغ القيم."
            elif rule.rule_type == "range":
                actual = self._decimal(row.get(cfg["column"]))
                minimum = self._decimal(cfg.get("minimum"))
                maximum = self._decimal(cfg.get("maximum"))
                if actual is not None and ((minimum is not None and actual < minimum) or (maximum is not None and actual > maximum)):
                    message = f"{cfg['column']} خارج المجال المسموح."
            elif rule.rule_type == "requires":
                condition = self._eval(cfg["when"], row)
                if condition is True:
                    missing = [name for name in cfg["columns"] if row.get(name) is None]
                    if missing:
                        message = f"عند تحقق الشرط يجب توفير الحقول: {', '.join(missing)}."
            elif rule.rule_type == "conditional":
                condition = self._eval(cfg["when"], row)
                if condition is True and self._eval(cfg["assert"], row) is not True:
                    message = str(cfg.get("message") or "الشرط الدلالي المحدد غير متحقق.")
            elif rule.rule_type == "mutually_exclusive":
                populated = [name for name in cfg["columns"] if row.get(name) is not None]
                maximum = int(cfg.get("maximum_populated", 1))
                if len(populated) > maximum:
                    message = f"الحقول {', '.join(populated)} متعارضة ويجب ألا يتجاوز عددها {maximum}."
            elif rule.rule_type == "copy_from_parent":
                parent = (parent_rows or {}).get(cfg["via_fk"]) or self._find_parent(table, row, cfg["via_fk"], pools)
                if parent is not None:
                    actual, expected = row.get(cfg["target"]), parent.get(cfg["parent_column"])
                    if actual != expected:
                        message = f"{cfg['target']} لا يطابق {parent.get(cfg['parent_column'])!r} في السجل الأب."
            elif rule.rule_type == "parent_consistency":
                left_parent = (parent_rows or {}).get(cfg["via_fk"]) or self._find_parent(table, row, cfg["via_fk"], pools)
                right_parent = (parent_rows or {}).get(cfg["other_via_fk"]) or self._find_parent(table, row, cfg["other_via_fk"], pools)
                if left_parent is not None and right_parent is None:
                    message = f"تعذر حل العلاقة الثانية {cfg['other_via_fk']} رغم وجود السجل الأب عبر {cfg['via_fk']}."
                elif right_parent is not None and left_parent is None:
                    message = f"تعذر حل العلاقة الأولى {cfg['via_fk']} رغم وجود السجل الأب عبر {cfg['other_via_fk']}."
                elif left_parent is not None and right_parent is not None:
                    left_value = left_parent.get(cfg["parent_column"])
                    right_value = right_parent.get(cfg["other_parent_column"])
                    if left_value != right_value:
                        message = (
                            f"العلاقتان {cfg['via_fk']} و{cfg['other_via_fk']} غير متوافقتين: "
                            f"{left_value!r} مقابل {right_value!r}."
                        )
            elif rule.rule_type == "state_transition":
                before, after = row.get(cfg["from_column"]), row.get(cfg["to_column"])
                allowed = cfg["allowed"].get(str(before), [])
                if before is not None and after is not None and after not in allowed:
                    message = f"انتقال الحالة من {before!r} إلى {after!r} غير مسموح."
            if message:
                issues.append(self._issue(rule, column, message))
        return issues

    def synchronise_datasets(self, valid_records: dict[str, list[dict[str, Any]]], valid_edge_records: dict[str, list[dict[str, Any]]], deferred_updates: list[Any] | None = None, row_is_valid: Any = None) -> list[str]:
        """Apply configured repairs to both valid datasets after all FK pools exist."""
        if not self.enabled:
            return []
        # Deferred updates are generated for the primary valid dataset only.
        # Applying them to valid-edge rows by matching PK values can mutate an
        # unrelated edge row that happens to reuse the same local PK.
        pools = {name: self._apply_deferred(name, rows, deferred_updates) for name, rows in valid_records.items()}
        for name, rows in valid_edge_records.items():
            pools.setdefault(name, []).extend(dict(row) for row in rows)
        warnings: list[str] = []
        for dataset in (valid_records, valid_edge_records):
            for table_name, rows in dataset.items():
                table = self.schema.tables.get(table_name)
                if table is None:
                    continue
                effective = (
                    self._apply_deferred(table_name, rows, deferred_updates)
                    if dataset is valid_records else [dict(row) for row in rows]
                )
                # For same-table temporal/overlap and hierarchy rules, evaluate
                # rows in stable population order. A row sees the valid records
                # already accepted before it, not future rows or itself.
                history = [] if dataset is valid_records else self._apply_deferred(
                    table_name, valid_records.get(table_name, []), deferred_updates
                )
                for index, row in enumerate(rows):
                    rule_pools = {name: list(items) for name, items in pools.items()}
                    rule_pools[table_name] = list(history)
                    parents = self._parent_map(table, effective[index], rule_pools)
                    repaired = self.reconcile_row(table, effective[index], parents, rule_pools)
                    accepted = repaired
                    if row_is_valid and not row_is_valid(table_name, repaired):
                        warnings.append(f"تعذر تطبيق إصلاح دلالي على {table_name} السجل {index + 1} لأنه سيكسر قيد SQL.")
                        accepted = effective[index]
                    else:
                        # Deferred FK columns remain represented by DeferredUpdate
                        # in GenerationResult. Preserve their original placeholders.
                        deferred_columns = {
                            u.column for u in (deferred_updates or [])
                            if dataset is valid_records
                            and u.table == table_name and getattr(u, "primary_key_column", None)
                            and row.get(u.primary_key_column) == u.primary_key_value
                        }
                        for key, value in repaired.items():
                            if key not in deferred_columns:
                                row[key] = value
                    history.append(dict(accepted))
        # Aggregates are reconciled only when an explicit/inferred rule has a safe
        # one-to-one parent-child path; no assumption is made about taxes/discounts.
        self._reconcile_cross_row_rules(valid_records, valid_edge_records, deferred_updates, warnings, row_is_valid)
        return warnings

    def _apply_deferred(self, table_name: str, rows: list[dict[str, Any]], deferred_updates: list[Any] | None) -> list[dict[str, Any]]:
        copied = [dict(row) for row in rows]
        for update in deferred_updates or []:
            if update.table != table_name:
                continue
            for row in copied:
                if row.get(update.primary_key_column) == update.primary_key_value:
                    row[update.column] = update.value
        return copied

    def _parent_map(self, table: Any, row: dict[str, Any], pools: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
        parents: dict[str, dict[str, Any]] = {}
        for fk in getattr(table, "foreign_keys", []) or []:
            value = row.get(fk.column)
            if value is None:
                continue
            parent = next((r for r in pools.get(fk.referenced_table, []) if r.get(fk.referenced_column) == value), None)
            if parent is not None:
                parents[fk.column] = parent
        return parents

    def _reconcile_cross_row_rules(self, valid: dict[str, list[dict[str, Any]]], edge: dict[str, list[dict[str, Any]]], deferred: list[Any] | None, warnings: list[str], row_is_valid: Any) -> None:
        # Keep parent row references pointing at the original output dictionaries
        # so derived aggregates are actually reflected in GenerationResult.
        child_effective = {name: self._apply_deferred(name, rows, deferred) for name, rows in valid.items()}
        for name, rows in edge.items():
            child_effective.setdefault(name, []).extend(dict(row) for row in rows)
        for rule in self.rules:
            cfg = rule.config
            if rule.rule_type == "aggregate" and cfg.get("repair") == "derive":
                parent_rows = list(valid.get(rule.table, [])) + list(edge.get(rule.table, []))
                children = child_effective.get(cfg["child_table"], [])
                child_fk = cfg["via_fk"]
                for parent in parent_rows:
                    pk = self._parent_reference_value(rule.table, parent, cfg)
                    if pk is None:
                        continue
                    related = [r for r in children if r.get(child_fk) == pk]
                    value = self._aggregate(related, cfg)
                    if value is not None:
                        target_table = self.schema.tables[rule.table]
                        if self._is_mutable(target_table, cfg["target"]):
                            converted = self._coerce_target(target_table, cfg["target"], value, cfg)
                            if row_is_valid and not row_is_valid(rule.table, {**parent, cfg["target"]: converted}):
                                warnings.append(f"لم يطبق مجموع {rule.rule_id} لأنه يكسر قيد SQL.")
                            else:
                                parent[cfg["target"]] = converted
            elif rule.rule_type == "balanced_group" and cfg.get("repair") == "derive":
                child_name = cfg["child_table"]
                child_table = self.schema.tables[child_name]
                child_fk = cfg["via_fk"]
                children = list(valid.get(child_name, [])) + list(edge.get(child_name, []))
                effective_children = child_effective.get(child_name, [])
                grouped: dict[Any, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
                # Pair original output rows with deferred-FK-aware copies.
                for source, effective in zip(children, effective_children):
                    group_key = effective.get(child_fk)
                    if group_key is not None:
                        grouped[group_key].append((source, effective))
                for parent_key, group in grouped.items():
                    if parent_key is None or not group:
                        continue
                    left = sum((self._decimal(e.get(cfg["left_sum"])) or Decimal("0") for _, e in group), Decimal("0"))
                    right = sum((self._decimal(e.get(cfg["right_sum"])) or Decimal("0") for _, e in group), Decimal("0"))
                    delta = left - right
                    if delta == 0:
                        continue
                    target_row, effective_row = group[-1]
                    target_col = cfg["right_sum"]
                    current = self._decimal(effective_row.get(target_col)) or Decimal("0")
                    replacement = current + delta
                    minimum = self._decimal(cfg.get("minimum_value", 0)) or Decimal("0")
                    if replacement < minimum or not self._is_mutable(child_table, target_col):
                        warnings.append(f"تعذر موازنة المجموعة في القاعدة {rule.rule_id} دون مخالفة القيود.")
                        continue
                    converted = self._coerce_target(child_table, target_col, replacement, cfg)
                    trial = {**target_row, target_col: converted}
                    if row_is_valid and not row_is_valid(child_name, trial):
                        warnings.append(f"لم يطبق إصلاح التوازن {rule.rule_id} لأنه يكسر قيد SQL.")
                    else:
                        target_row[target_col] = converted

    def _parent_reference_value(self, parent_table_name: str, parent: dict[str, Any], cfg: dict[str, Any]) -> Any:
        child = self.schema.tables[cfg["child_table"]]
        fk_column = next((c for c in child.columns if c.name == cfg["via_fk"]), None)
        fk = getattr(fk_column, "foreign_key", None) if fk_column else None
        if fk is None or fk.referenced_table != parent_table_name:
            return None
        return parent.get(fk.referenced_column)

    def _aggregate(self, rows: list[dict[str, Any]], cfg: dict[str, Any]) -> Decimal | int | None:
        op = cfg["operation"]
        if op == "count":
            return len(rows)
        values = [self._decimal(row.get(cfg.get("value_column"))) for row in rows]
        values = [v for v in values if v is not None]
        if not values:
            return Decimal("0") if op == "sum" else None
        if op == "sum": return sum(values, Decimal("0"))
        if op == "avg": return sum(values, Decimal("0")) / Decimal(len(values))
        if op == "min": return min(values)
        if op == "max": return max(values)
        return None

    def audit_datasets(self, valid_records: dict[str, list[dict[str, Any]]], valid_edge_records: dict[str, list[dict[str, Any]]], deferred_updates: list[Any] | None = None) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        pools: dict[str, list[dict[str, Any]]] = {
            name: self._apply_deferred(name, rows, deferred_updates)
            for name, rows in valid_records.items()
        }
        for name, rows in valid_edge_records.items():
            pools.setdefault(name, []).extend(dict(row) for row in rows)
        issues: list[dict[str, Any]] = []
        for dataset_name, dataset in (("valid", valid_records), ("valid_edge", valid_edge_records)):
            for table_name, rows in dataset.items():
                table = self.schema.tables.get(table_name)
                if table is None:
                    continue
                effective = (
                    self._apply_deferred(table_name, rows, deferred_updates)
                    if dataset is valid_records else [dict(row) for row in rows]
                )
                for index, row in enumerate(effective, start=1):
                    parents = self._parent_map(table, row, pools)
                    for issue in self.validate_row(table, row, pools, parents):
                        issues.append({**issue, "dataset": dataset_name, "row_index": index})
        # Cross-row rules are evaluated over the combined valid population,
        # including valid edge rows. Mark this explicitly in the report so it
        # is not confused with a single table's row-by-row scan.
        for issue in self._audit_cross_row(pools):
            issue.setdefault("dataset", "combined_valid")
            issues.append(issue)
        return issues

    def _audit_cross_row(self, pools: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        for rule in self.rules:
            cfg = rule.config
            if rule.rule_type == "aggregate":
                child = self.schema.tables[cfg["child_table"]]
                fk_col = next(c for c in child.columns if c.name == cfg["via_fk"])
                fk = fk_col.foreign_key
                for index, parent in enumerate(pools.get(rule.table, []), start=1):
                    reference = parent.get(fk.referenced_column)
                    if reference is None:
                        continue  # NULL does not identify a related child set.
                    related = [r for r in pools.get(cfg["child_table"], []) if r.get(cfg["via_fk"]) == reference]
                    expected = self._aggregate(related, cfg)
                    actual = self._decimal(parent.get(cfg["target"]))
                    expected_d = self._decimal(expected)
                    tolerance = self._decimal(cfg.get("tolerance", 0)) or Decimal("0")
                    if expected_d is not None and (actual is None or abs(actual - expected_d) > tolerance):
                        issues.append(self._issue(rule, cfg["target"], f"{cfg['target']} لا يساوي {cfg['operation']}({cfg.get('value_column', '*') if cfg['operation'] != 'count' else '*'}) للسجلات التابعة.", dataset="combined_valid", row_index=index))
            elif rule.rule_type == "balanced_group":
                child_name = cfg["child_table"]
                child = self.schema.tables[child_name]
                fk_col = next(c for c in child.columns if c.name == cfg["via_fk"])
                fk = fk_col.foreign_key
                grouped: dict[Any, list[dict[str, Any]]] = defaultdict(list)
                for row in pools.get(child_name, []):
                    group_key = row.get(cfg["via_fk"])
                    if group_key is not None:
                        grouped[group_key].append(row)
                tolerance = self._decimal(cfg.get("tolerance", 0)) or Decimal("0")
                for key, rows in grouped.items():
                    left = sum((self._decimal(r.get(cfg["left_sum"])) or Decimal("0") for r in rows), Decimal("0"))
                    right = sum((self._decimal(r.get(cfg["right_sum"])) or Decimal("0") for r in rows), Decimal("0"))
                    if abs(left - right) > tolerance:
                        issues.append(self._issue(rule, cfg["left_sum"], f"المجموعة المرتبطة بالقيمة {key!r} غير متوازنة: {left} مقابل {right}.", dataset="combined_valid"))
            elif rule.rule_type == "acyclic_reference":
                table_rows = pools.get(rule.table, [])
                id_col, parent_col = cfg["primary_key"], cfg["via_fk"]
                graph = {row.get(id_col): row.get(parent_col) for row in table_rows if row.get(id_col) is not None and row.get(parent_col) is not None}
                state: dict[Any, int] = {}
                cycle_nodes: set[Any] = set()
                def visit(node: Any, stack: list[Any]) -> None:
                    mark = state.get(node, 0)
                    if mark == 1:
                        try:
                            cycle_nodes.update(stack[stack.index(node):])
                        except ValueError:
                            cycle_nodes.add(node)
                        return
                    if mark == 2:
                        return
                    state[node] = 1
                    parent = graph.get(node)
                    if parent in graph:
                        visit(parent, stack + [parent])
                    state[node] = 2
                for node in graph:
                    visit(node, [node])
                if cycle_nodes:
                    issues.append(self._issue(rule, parent_col, f"العلاقة الهرمية تحتوي دورة بين المعرفات: {', '.join(map(str, sorted(cycle_nodes, key=str)[:8]))}.", dataset="combined_valid"))
            elif rule.rule_type == "non_overlapping_periods":
                rows = pools.get(rule.table, [])
                grouped: dict[tuple[Any, ...], list[tuple[int, dict[str, Any]]]] = defaultdict(list)
                for row_index, row in enumerate(rows, start=1):
                    group_key = tuple(row.get(name) for name in cfg["group_by"])
                    # NULL group keys do not identify a common resource/entity.
                    if any(value is None for value in group_key):
                        continue
                    grouped[group_key].append((row_index, row))
                allow_touching = bool(cfg.get("allow_touching", True))
                for group_key, members in grouped.items():
                    for left_index in range(len(members)):
                        left_row_index, left_row = members[left_index]
                        left_start = self._temporal(left_row.get(cfg["start"]))
                        left_end = self._temporal(left_row.get(cfg["end"]))
                        if left_start is None or left_end is None:
                            continue
                        left_order = self._compare(left_end, left_start, "lt")
                        if left_order is None:
                            issues.append(self._issue(rule, cfg["end"], "تعذرت مقارنة بداية الفترة ونهايتها.", dataset="combined_valid", row_index=left_row_index))
                            continue
                        if left_order is True:
                            issues.append(self._issue(rule, cfg["end"], "نهاية الفترة تسبق بدايتها.", dataset="combined_valid", row_index=left_row_index))
                            continue
                        for right_index in range(left_index + 1, len(members)):
                            right_row_index, right_row = members[right_index]
                            right_start = self._temporal(right_row.get(cfg["start"]))
                            right_end = self._temporal(right_row.get(cfg["end"]))
                            if right_start is None or right_end is None:
                                continue
                            right_order = self._compare(right_end, right_start, "lt")
                            if right_order is None:
                                issues.append(self._issue(rule, cfg["end"], "تعذرت مقارنة بداية الفترة ونهايتها.", dataset="combined_valid", row_index=right_row_index))
                                continue
                            if right_order is True:
                                issues.append(self._issue(rule, cfg["end"], "نهاية الفترة تسبق بدايتها.", dataset="combined_valid", row_index=right_row_index))
                                continue
                            operator = "lt" if allow_touching else "lte"
                            first = self._compare(left_start, right_end, operator)
                            second = self._compare(right_start, left_end, operator)
                            if first is None or second is None:
                                issues.append(self._issue(rule, cfg["start"], "تعذرت مقارنة فترتين؛ تحقق من صيغ التواريخ والمناطق الزمنية.", dataset="combined_valid", row_index=left_row_index))
                            elif first and second:
                                issue = self._issue(rule, cfg["start"], f"الفترة تتداخل مع سجل آخر في المجموعة {group_key!r} (السجل {right_row_index}).", dataset="combined_valid", row_index=left_row_index)
                                issue["related_row_index"] = right_row_index
                                issues.append(issue)
            elif rule.rule_type == "relationship_count":
                child = self.schema.tables[cfg["child_table"]]
                fk_col = next(c for c in child.columns if c.name == cfg["via_fk"])
                fk = fk_col.foreign_key
                grouped = defaultdict(int)
                for row in pools.get(cfg["child_table"], []):
                    grouped[row.get(cfg["via_fk"])] += 1
                for index, parent in enumerate(pools.get(rule.table, []), start=1):
                    parent_value = parent.get(fk.referenced_column)
                    if parent_value is None:
                        issues.append(self._issue(rule, cfg["via_fk"], "تعذر فحص عدد السجلات التابعة لأن قيمة المفتاح المرجعي في السجل الأب NULL.", dataset="combined_valid", row_index=index))
                        continue
                    count = grouped.get(parent_value, 0)
                    minimum, maximum = cfg.get("minimum"), cfg.get("maximum")
                    if minimum is not None and count < int(minimum):
                        issues.append(self._issue(rule, cfg["via_fk"], f"عدد السجلات التابعة {count} أقل من الحد الأدنى {minimum}.", dataset="combined_valid", row_index=index))
                    if maximum is not None and count > int(maximum):
                        issues.append(self._issue(rule, cfg["via_fk"], f"عدد السجلات التابعة {count} يتجاوز الحد الأقصى {maximum}.", dataset="combined_valid", row_index=index))
        return issues
