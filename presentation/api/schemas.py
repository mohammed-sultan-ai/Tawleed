"""Version 1 HTTP response contracts for the public Tawleed API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ai.analysis_models import SourceAlignmentAssessment
from application.contracts import (
    AIProviderValidationInput,
    ExportInput,
    GenerationInput,
    WorkspaceApprovalInput,
    WorkspaceInput,
    WorkspaceModeInput,
    WorkspaceImproveInput,
)


class APIHealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: Literal["Tawleed"] = "Tawleed"
    version: str


class APIMessage(BaseModel):
    status: str = "ok"
    message: str


class AIProviderInfo(BaseModel):
    name: str
    default_model: str
    models: dict[str, str]


class AIProvidersResponse(BaseModel):
    providers: dict[str, AIProviderInfo]


class AIValidationResponse(BaseModel):
    status: Literal["ok"]
    provider: Literal["groq", "gemini"]
    details: dict[str, Any] = Field(default_factory=dict)


class WorkspacePrepareResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    mode: Literal["combined", "ai", "sql"]
    analysis: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    source_alignment: SourceAlignmentAssessment | None = None
    schema_data: dict[str, Any] | None = Field(default=None, alias="schema")
    ddl: str = ""
    preview_ddl: str = ""
    preview_schema_data: dict[str, Any] | None = Field(default=None, alias="preview_schema")
    status: Literal[
        "ready", "sql_invalid", "schema_mismatch", "source_mismatch", "source_alignment_unresolved"
    ] = "ready"
    diagnostic: dict[str, Any] | None = None
    support_blockers: list[str] = Field(default_factory=list)
    schema_consistency_issues: list[str] = Field(default_factory=list)
    review_attempts: int | None = None
    review_id: str | None = None
    review_status: Literal["ready_for_approval"] | None = None
    input_fingerprint: str | None = None
    workflow_mode: Literal["as_is", "improve"] | None = None
    selected_suggestion_ids: list[str] = Field(default_factory=list)


class WorkspaceImprovementResponse(BaseModel):
    improved_sql: str
    summary_ar: str
    applied_suggestions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    support_blockers: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    original_sql: str


class WorkspaceApprovalResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    approval_status: Literal["approved"] | None = None
    review_id: str | None = None
    input_fingerprint: str | None = None
    approval_id: str | None = None
    ddl: str
    schema_data: dict[str, Any] = Field(alias="schema")
    generation_rules: dict[str, Any] = Field(default_factory=dict)
    compilation: dict[str, Any] | None = None
    analysis: dict[str, Any] | None = None


class GenerationMetrics(BaseModel):
    tables: int
    columns: int
    relationships: int
    valid_records: int
    valid_edge_records: int
    invalid_tests: int
    tested_records: int
    expected_failures: int
    unexpected_failures: int
    unverified_failures: int


class GenerationResponse(BaseModel):
    generation_result: dict[str, Any]
    validation: dict[str, Any]
    business_rule_issues: list[dict[str, Any]] = Field(default_factory=list)
    business_rules_available: bool
    business_rules_enabled: bool
    ai_analysis: dict[str, Any] | None = None
    ai_metadata: dict[str, Any] | None = None
    compilation: dict[str, Any] = Field(default_factory=dict)
    metrics: GenerationMetrics
    overall_status: Literal[
        "SUCCESS",
        "PARTIALLY_VERIFIED",
        "EXPECTED_FAILURE",
        "UNEXPECTED_FAILURE",
        "NOT_VERIFIED",
    ]


__all__ = [
    "AIProviderInfo",
    "AIProviderValidationInput",
    "AIProvidersResponse",
    "AIValidationResponse",
    "APIHealthResponse",
    "APIMessage",
    "ExportInput",
    "GenerationInput",
    "GenerationMetrics",
    "GenerationResponse",
    "WorkspaceApprovalInput",
    "WorkspaceApprovalResponse",
    "WorkspaceImprovementResponse",
    "WorkspaceInput",
    "WorkspacePrepareResponse",
]
