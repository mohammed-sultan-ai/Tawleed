"""Application orchestration for generation, SQLite verification and rule checks."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.business_rule_validator import validate_generation_business_rules
from core.data_validator import DataValidator
from core.generation_engine import GenerationEngine
from domain.models import GenerationConfig, GenerationResult, ValidationSummary
from application.services.schema_service import parse_ddl


@dataclass(frozen=True)
class GenerationOutcome:
    result: GenerationResult
    validation: ValidationSummary
    business_rule_issues: list[dict[str, Any]]
    business_rules_available: bool
    business_rules_enabled: bool


def generate_data(*, ddl: str, records_per_table: int = 10, edge_case_mode: bool = True,
                  seed: int | None = 42, use_seed: bool = False,
                  business_rules: dict[str, Any] | None = None,
                  use_business_rules: bool = True,
                  business_rules_available: bool | None = None) -> GenerationOutcome:
    """Generate and verify records using the canonical engine.

    ``business_rules_available`` describes whether the submitted system
    specification contains any business rules, including rules that the
    current compiler cannot apply.  ``use_business_rules`` records the user's
    toggle state, not whether the resulting rule dictionary happens to be
    non-empty.  Keeping these meanings separate prevents the Web API and the
    Streamlit UI from reporting different verification coverage.
    """
    schema = parse_ddl(ddl)
    declared_rules_available = (
        bool(business_rules) if business_rules_available is None else bool(business_rules_available)
    )
    active_rules = dict(business_rules or {}) if use_business_rules else {}
    config = GenerationConfig(
        records_per_table=records_per_table,
        edge_case_mode=edge_case_mode,
        seed=seed if use_seed else None,
        business_rules=active_rules,
    )
    result = GenerationEngine(schema, config).generate()
    validation = DataValidator().validate(result)
    issues = validate_generation_business_rules(schema, result, active_rules)
    return GenerationOutcome(
        result=result,
        validation=validation,
        business_rule_issues=issues,
        business_rules_available=declared_rules_available,
        business_rules_enabled=bool(use_business_rules),
    )
