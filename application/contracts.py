"""Transport-independent request contracts for application use cases."""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class WorkspaceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    description: str = ""
    ddl: str = ""
    provider: Literal["groq", "gemini"] = "groq"
    model: str | None = None
    api_key: str = Field(min_length=1, max_length=4096)


class AIProviderValidationInput(BaseModel):
    """Narrow request contract used only to validate a provider connection."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: Literal["groq", "gemini"] = "groq"
    model: str | None = None
    api_key: str = Field(min_length=1, max_length=4096)


class WorkspaceModeInput(BaseModel):
    """The user's explicit choice after the initial AI review."""
    model_config = ConfigDict(extra="forbid")
    review_id: str = Field(min_length=16, max_length=256)
    input_fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    mode: Literal["as_is", "improve"]
    selected_suggestion_ids: list[str] = Field(default_factory=list, max_length=100)


class WorkspaceImproveInput(BaseModel):
    """Ask AI to build a draft SQL version from the accepted suggestions."""
    model_config = ConfigDict(extra="forbid")
    review_id: str = Field(min_length=16, max_length=256)
    input_fingerprint: str = Field(min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$")
    api_key: str = Field(min_length=1, max_length=4096)


class WorkspaceApprovalInput(BaseModel):
    """Backward-compatible workspace approval request.

    The original fields remain available for the existing v1 client contract.
    Supplying any review-session field opts into the session-bound approval
    flow, which requires all three fields together.
    """
    model_config = ConfigDict(extra="forbid")
    analysis: dict[str, Any] | None = None
    ddl: str = ""
    generation_rules: dict[str, Any] = Field(default_factory=dict)
    review_id: str | None = Field(default=None, min_length=16, max_length=256)
    input_fingerprint: str | None = Field(
        default=None, min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$"
    )
    confirmed: bool | None = None

    @model_validator(mode="after")
    def validate_session_approval_fields(self) -> "WorkspaceApprovalInput":
        session_fields = (self.review_id, self.input_fingerprint, self.confirmed)
        if any(value is not None for value in session_fields):
            if not all(value is not None for value in session_fields):
                raise ValueError("يتطلب اعتماد جلسة المراجعة review_id وinput_fingerprint وconfirmed معاً.")
            if self.confirmed is not True:
                raise ValueError("يجب تأكيد موافقة المستخدم الصريحة لاعتماد جلسة المراجعة.")
            if self.analysis is not None or self.ddl.strip() or self.generation_rules:
                raise ValueError("عند اعتماد جلسة مراجعة، يسترجع الخادم التحليل وSQL والقواعد من الجلسة؛ لا ترسل نسخاً من العميل.")
        return self


class GenerationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Keep the legacy fields in the v1 schema for transition compatibility.
    # The API never trusts client-provided AI analysis, compilation or rules;
    # they are loaded from the approved server-side review session.
    ddl: str = Field(min_length=1)
    records_per_table: int = Field(default=10, ge=1, le=100)
    edge_case_mode: bool = True
    seed: int | None = 42
    use_seed: bool = False
    use_business_rules: bool = True
    business_rules: dict[str, Any] = Field(default_factory=dict)
    ai_analysis: dict[str, Any] | None = None
    ai_metadata: dict[str, Any] | None = None
    compilation: dict[str, Any] | None = None
    review_id: str = Field(min_length=16, max_length=256)
    approval_id: str = Field(min_length=32, max_length=256)
    input_fingerprint: str = Field(
        min_length=64, max_length=64, pattern=r"^[a-f0-9]{64}$"
    )

    @model_validator(mode="after")
    def validate_generation_authorization(self) -> "GenerationInput":
        if self.use_seed and self.seed is None:
            raise ValueError("seed مطلوب عند تفعيل use_seed.")
        return self


class ExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    generation_result: dict[str, Any]
    validation: dict[str, Any]
    business_rule_issues: list[dict[str, Any]] = Field(default_factory=list)
    ai_analysis: dict[str, Any] | None = None
    ai_metadata: dict[str, Any] | None = None
    compilation: dict[str, Any] | None = None
    business_rules_available: bool = False
    business_rules_enabled: bool = True
