"""Pydantic models that describe a parsed relational schema and generation output.

Every structure in this file is deliberately independent from the web interface.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class ColumnKind(str, Enum):
    """Coarse SQL type family used by the rule registry."""

    INTEGER = "integer"
    DECIMAL = "decimal"
    TEXT = "text"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    TIME = "time"
    BLOB = "blob"
    UNKNOWN = "unknown"


class ForeignKey(BaseModel):
    """A foreign-key component represented by one child/parent column pair.

    Composite constraints are detected by the parser and marked explicitly.
    The current generator does not support assigning composite key components
    atomically, so those constraints must not be treated as independent FKs.
    """

    column: str
    referenced_table: str
    referenced_column: str = ""
    on_delete: str | None = None
    on_update: str | None = None
    name: str | None = None
    is_composite: bool = False


class CheckConstraint(BaseModel):
    name: str | None = None
    expression: str
    columns: list[str] = Field(default_factory=list)


class UniqueConstraint(BaseModel):
    name: str | None = None
    columns: list[str] = Field(default_factory=list)


class PrimaryKey(BaseModel):
    name: str | None = None
    columns: list[str] = Field(default_factory=list)


class ColumnDef(BaseModel):
    name: str
    sql_type: str = "TEXT"
    kind: ColumnKind = ColumnKind.TEXT
    nullable: bool = True
    is_primary_key: bool = False
    is_autoincrement: bool = False
    unique: bool = False
    default: str | None = None
    check_expressions: list[str] = Field(default_factory=list)
    max_length: int | None = None
    foreign_key: ForeignKey | None = None


class TableSchema(BaseModel):
    name: str
    columns: list[ColumnDef] = Field(default_factory=list)
    primary_key: PrimaryKey | None = None
    foreign_keys: list[ForeignKey] = Field(default_factory=list)
    unique_constraints: list[UniqueConstraint] = Field(default_factory=list)
    check_constraints: list[CheckConstraint] = Field(default_factory=list)

    def column(self, name: str) -> ColumnDef | None:
        target = name.strip('"`[]').lower()
        for col in self.columns:
            if col.name.lower() == target:
                return col
        return None

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]


class DatabaseSchema(BaseModel):
    tables: dict[str, TableSchema] = Field(default_factory=dict)
    source_sql: str = ""
    sqlite_ddl: list[str] = Field(default_factory=list)
    parse_warnings: list[str] = Field(default_factory=list)
    unsupported_features: list[str] = Field(default_factory=list)

    @property
    def table_names(self) -> list[str]:
        return list(self.tables.keys())


class GenerationConfig(BaseModel):
    records_per_table: int = Field(default=10, ge=1, le=100)
    edge_case_mode: bool = False
    seed: int | None = None
    locale: str = "en_US"
    business_rules: dict[str, Any] = Field(default_factory=dict)


class EdgeCaseRecord(BaseModel):
    table: str
    column: str
    category: Literal["valid_edge", "constraint_violation"]
    value: Any
    description: str
    expected_validation_outcome: Literal["success", "expected_failure"]
    row_index: int | None = None
    # Populated for deliberately invalid records so SQLite validation can
    # confirm the record failed for the constraint it was designed to test.
    intended_constraint: str | None = None
    # Exact target information prevents a generic SQLite error (for example,
    # UNIQUE) from being mistaken for proof that the intended constraint was
    # violated. Composite constraints keep their full ordered column list.
    intended_columns: list[str] = Field(default_factory=list)
    intended_detail: str | None = None
    intended_constraint_name: str | None = None


class DeferredUpdate(BaseModel):
    """A temporary NULL foreign key that is filled in after its parent table exists."""

    table: str
    primary_key_column: str
    primary_key_value: Any
    column: str
    value: Any
    reason: str


class GenerationResult(BaseModel):
    parsed_schema: DatabaseSchema
    config: GenerationConfig
    insertion_order: list[str] = Field(default_factory=list)
    blocked_tables: list[str] = Field(default_factory=list)
    cycles: list[list[str]] = Field(default_factory=list)
    valid_records: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    valid_edge_records: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    invalid_records: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    edge_case_metadata: list[EdgeCaseRecord] = Field(default_factory=list)
    deferred_updates: list[DeferredUpdate] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def total_valid_records(self) -> int:
        return sum(len(rows) for rows in self.valid_records.values())

    @property
    def total_valid_edge_records(self) -> int:
        return sum(len(rows) for rows in self.valid_edge_records.values())

    @property
    def total_invalid_records(self) -> int:
        return sum(len(rows) for rows in self.invalid_records.values())


class ValidationDetail(BaseModel):
    table: str
    row_index: int
    record_type: Literal["valid", "valid_edge", "invalid_test"]
    status: Literal[
        "SUCCESS",
        "EXPECTED_FAILURE",
        "UNEXPECTED_FAILURE",
        "UNEXPECTED_SUCCESS",
        "UNVERIFIED_FAILURE",
    ]
    error_type: str | None = None
    message: str = ""


class ValidationSummary(BaseModel):
    total_records_tested: int = 0
    successfully_inserted: int = 0
    failed_insertions: int = 0
    valid_records_tested: int = 0
    valid_edge_records_tested: int = 0
    invalid_tests_tested: int = 0
    foreign_key_violations: int = 0
    not_null_violations: int = 0
    unique_violations: int = 0
    check_violations: int = 0
    other_sql_errors: int = 0
    expected_failures: int = 0
    unexpected_failures: int = 0
    unexpected_successes: int = 0
    unverified_failures: int = 0
    status: Literal["SUCCESS", "EXPECTED_FAILURE", "UNEXPECTED_FAILURE"] = "SUCCESS"
    pragma_foreign_key_check: list[str] = Field(default_factory=list)
    pragma_integrity_check: str = ""
    setup_errors: list[str] = Field(default_factory=list)
    details: list[ValidationDetail] = Field(default_factory=list)
