"""Independent, local-only generation engine for Tawleed.

This package has no dependency on Streamlit. Every module here can be used
from scripts, tests, or any other front-end.
"""

from .schema_models import (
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
    "CheckConstraint",
    "ColumnDef",
    "ColumnKind",
    "DatabaseSchema",
    "DeferredUpdate",
    "EdgeCaseRecord",
    "ForeignKey",
    "GenerationConfig",
    "GenerationResult",
    "PrimaryKey",
    "TableSchema",
    "UniqueConstraint",
    "ValidationDetail",
    "ValidationSummary",
]
