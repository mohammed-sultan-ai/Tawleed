"""Stable domain-model boundary.

The tested engine models remain canonically implemented in ``core.schema_models``
for backward compatibility. This module is the public domain import surface for
new application/API code. It intentionally contains no UI or infrastructure logic.
"""
from core.schema_models import (  # noqa: F401
    CheckConstraint,
    ColumnDef,
    ColumnKind,
    DatabaseSchema,
    DeferredUpdate,
    EdgeCaseRecord,
    ForeignKey,
    GenerationConfig,
    GenerationResult,
    PrimaryKey,
    TableSchema,
    UniqueConstraint,
    ValidationDetail,
    ValidationSummary,
)

__all__ = [
    "CheckConstraint", "ColumnDef", "ColumnKind", "DatabaseSchema",
    "DeferredUpdate", "EdgeCaseRecord", "ForeignKey", "GenerationConfig",
    "GenerationResult", "PrimaryKey", "TableSchema", "UniqueConstraint",
    "ValidationDetail", "ValidationSummary",
]
