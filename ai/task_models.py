"""Structured response contracts for SQL diagnosis and assisted improvements."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ai.analysis_models import _validate_arabic_text


class StrictTaskModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SQLDiagnosticIssue(StrictTaskModel):
    severity: Literal["error", "warning"]
    location: str = ""
    message_ar: str = Field(min_length=1)
    suggested_fix_ar: str = Field(min_length=1)

    @field_validator("message_ar", "suggested_fix_ar")
    @classmethod
    def arabic_text(cls, value: str, info) -> str:
        return _validate_arabic_text(value, info.field_name)


class SQLDiagnostic(StrictTaskModel):
    is_repairable: bool
    summary_ar: str = Field(min_length=1)
    issues: list[SQLDiagnosticIssue] = Field(default_factory=list)
    corrected_sql: str = ""
    warnings: list[str] = Field(default_factory=list)

    @field_validator("summary_ar")
    @classmethod
    def arabic_summary(cls, value: str) -> str:
        return _validate_arabic_text(value, "summary_ar")

    @field_validator("corrected_sql")
    @classmethod
    def sql_size(cls, value: str) -> str:
        if len(value) > 100_000:
            raise ValueError("SQL المقترح أطول من الحد المسموح")
        return value


class SQLImprovementResult(StrictTaskModel):
    improved_sql: str = Field(min_length=1)
    summary_ar: str = Field(min_length=1)
    applied_suggestions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("summary_ar")
    @classmethod
    def arabic_summary(cls, value: str) -> str:
        return _validate_arabic_text(value, "summary_ar")

    @field_validator("improved_sql")
    @classmethod
    def sql_size(cls, value: str) -> str:
        if len(value) > 100_000:
            raise ValueError("SQL المحسّن أطول من الحد المسموح")
        return value


def _object(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def build_sql_diagnostic_json_schema() -> dict:
    string = {"type": "string"}
    issue = _object({
        "severity": {"type": "string", "enum": ["error", "warning"]},
        "location": string,
        "message_ar": string,
        "suggested_fix_ar": string,
    }, ["severity", "location", "message_ar", "suggested_fix_ar"])
    return _object({
        "is_repairable": {"type": "boolean"},
        "summary_ar": string,
        "issues": {"type": "array", "items": issue},
        "corrected_sql": string,
        "warnings": {"type": "array", "items": string},
    }, ["is_repairable", "summary_ar", "issues", "corrected_sql", "warnings"])


def build_sql_improvement_json_schema() -> dict:
    string = {"type": "string"}
    return _object({
        "improved_sql": string,
        "summary_ar": string,
        "applied_suggestions": {"type": "array", "items": string},
        "warnings": {"type": "array", "items": string},
    }, ["improved_sql", "summary_ar", "applied_suggestions", "warnings"])
